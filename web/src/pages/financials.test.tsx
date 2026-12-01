import { QueryClient } from '@tanstack/react-query';
import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { toast } from 'sonner';
import type { PlanResponse } from '@/api/types';
import { formatExactINR } from '@/lib/format';
import { rememberPlan, usePlanLibrary } from '@/lib/plan-library';
import { mockPlan } from '@/mocks/fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { plans } from '@/mocks/optimizer-fixtures';
import { mockFinancials } from '@/mocks/procurement-fixtures';
import { renderWorkspace } from '@/test/render-workspace';
import Financials from './financials';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));

function openFinancials(plan: PlanResponse) {
  plans.set(plan.plan_id, plan);
  rememberPlan(plan.plan_id);
  return renderWorkspace(
    '/app/financials',
    Financials,
    new QueryClient({
      defaultOptions: { queries: { retry: false } },
    }),
    '?plan=' + plan.plan_id,
  );
}

describe('Plan financials', () => {
  it('shows null reasons, exact projected amounts, and reconciled payment commitments', async () => {
    const plan = mockPlan({ budget: 25_000_000 });
    plan.metrics.expected_profit += 120;
    openFinancials(plan);
    const strip = within(
      await screen.findByRole('group', { name: 'Projected financials' }),
    );
    expect(strip.getAllByText('Projected', { exact: true })).toHaveLength(8);
    for (const label of ['Expected salvage', 'Expected refunds']) {
      expect(
        within(strip.getByRole('region', { name: label })).getByText(
          'Not modelled',
        ),
      ).toHaveAccessibleDescription(new RegExp(label));
    }
    expect(
      screen.getByText(/Saved line recovery does not reconcile/),
    ).toBeVisible();
    expect(
      screen.getByText(
        'No compatible simulated session has been linked to this plan.',
      ),
    ).toBeVisible();
    expect(
      screen.getAllByText(
        'Deferred payment timing is not modeled by the ledger.',
      ).length,
    ).toBeGreaterThan(0);
    const committed = formatExactINR(plan.metrics.spend);
    expect(
      strip.getByRole('region', { name: 'Committed capital' }),
    ).toHaveTextContent(committed);
    const payments = within(
      screen.getByRole('table', { name: 'Plan payments' }),
    );
    expect(
      payments.getByRole('row', { name: /^Total payments/ }),
    ).toHaveTextContent(committed);
    expect(payments.getAllByText('Not scheduled').length).toBeGreaterThan(0);
    expect(screen.getByText(/Residual between saved profit/)).toHaveTextContent(
      formatExactINR(120),
    );
    expect(screen.getByText(/Difference =/)).toHaveTextContent(
      'Difference = ₹0',
    );
    expect(
      screen.getByRole('img', { name: 'Projected weekly cash flow' }),
    ).toBeVisible();
  });

  it('shows a realized ledger separately with its session and revealed week', async () => {
    const plan = mockPlan({ budget: 25_000_000 });
    server.use(
      http.get('*/api/v1/plans/:plan_id/financials', () =>
        HttpResponse.json({
          ...mockFinancials(plan),
          realized: {
            basis: 'realized',
            session_id: 'sim-12',
            revealed_week: '2026-11-30',
            cost: 800,
            revenue: 1000,
            profit: 200,
          },
          realized_reason: null,
        }),
      ),
    );
    openFinancials(plan);
    const strip = within(
      await screen.findByRole('group', { name: 'Realized financials' }),
    );
    expect(strip.getByRole('region', { name: 'Profit' })).toHaveTextContent(
      '₹200',
    );
    expect(
      screen.getByRole('link', { name: 'Session sim-12' }),
    ).toHaveAttribute('href', expect.stringContaining('session=sim-12'));
    expect(screen.getByText('30 Nov 2026')).toBeVisible();
  });

  it('clears the selection and never shows the raw error when a plan expires during lookup', async () => {
    const plan = mockPlan({ budget: 25_000_000 });
    const notice = vi.spyOn(toast, 'info');
    server.use(
      http.get('*/api/v1/plans/:plan_id/financials', () => {
        plans.delete(plan.plan_id);
        return problem(404, 'Not Found', 'Unknown plan: ' + plan.plan_id);
      }),
    );
    const { history } = openFinancials(plan);
    expect(
      await screen.findByRole('heading', {
        name: 'Select a plan to review financials',
      }),
    ).toBeVisible();
    expect(new URLSearchParams(history.location.search).has('plan')).toBe(
      false,
    );
    expect(screen.getByRole('combobox', { name: 'Plan' })).toHaveValue('');
    expect(usePlanLibrary.getState().entries).toEqual([]);
    expect(notice).toHaveBeenCalledWith(
      'That plan is no longer on the server',
      expect.objectContaining({ id: 'missing-plan' }),
    );
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
  });
});
