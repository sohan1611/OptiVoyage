import { plans } from '@/mocks/optimizer-fixtures';
import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { renderWorkspace } from '@/test/render-workspace';
import { usePlanningStore } from '@/api/planning-store';
import type { PlanRequest } from '@/api/types';
import { mockPlan } from '@/mocks/fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { formatINR, formatPct } from '@/lib/format';
import Optimizer from './optimizer';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openStudio() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return renderWorkspace(
    '/app/optimizer',
    Optimizer,
    cache,
    window.location.search,
  );
}
async function ready() {
  return screen.findByRole('table', { name: 'Buy plan' });
}
describe('Optimizer Studio', () => {
  it('includes a print-only header and full plan table', async () => {
    openStudio();
    await ready();
    const print = screen.getByTestId('print-plan');
    expect(print).toHaveTextContent(
      'Simulated data · small · as of 20 Nov 2026',
    );
    expect(print).toHaveTextContent('Expected profit');
    expect(print.querySelectorAll('tbody tr').length).toBeGreaterThan(0);
    expect(print).toHaveAttribute('aria-hidden', 'true');
  });
  it('applies the budget and raised risk appetite from stress navigation', async () => {
    window.history.replaceState(
      null,
      '',
      '/app/optimizer?budget=25000000&risk_aversion=2.5',
    );
    usePlanningStore.setState({ budget: 50_000_000 });
    try {
      openStudio();
      await ready();
      expect(
        screen.getByRole('slider', { name: 'Risk appetite λ' }),
      ).toHaveAttribute('aria-valuenow', '2.5');
      expect(
        screen.getByRole('spinbutton', { name: 'Maximum budget (₹)' }),
      ).toHaveValue(25_000_000);
      expect(usePlanningStore.getState().budget).toBe(25_000_000);
    } finally {
      window.history.replaceState(null, '', '/');
    }
  });
  it('loads a fast plan, exposes unavailable risk metrics and synchronizes the keyboard budget slider and numeric input', async () => {
    const user = userEvent.setup();
    usePlanningStore.setState({ budget: 25_000_000 });
    openStudio();
    await ready();
    expect(screen.getByText('Fast estimate')).toBeInTheDocument();
    const budget = screen.getByRole('slider', { name: 'Maximum budget' });
    expect(budget).toHaveAttribute(
      'aria-valuetext',
      formatINR(25_000_000, { compact: false }),
    );
    expect(
      screen.getByRole('spinbutton', { name: 'Maximum budget (₹)' }),
    ).toHaveValue(25_000_000);
    expect(
      screen.getAllByRole('button', {
        name: 'Available after exact optimization',
      }),
    ).toHaveLength(2);
    await user.tab();
    budget.focus();
    await user.keyboard('{End}');
    expect(usePlanningStore.getState().budget).toBe(250_000_000);
    expect(
      screen.getByRole('spinbutton', { name: 'Maximum budget (₹)' }),
    ).toHaveValue(250_000_000);
    fireEvent.change(
      screen.getByRole('spinbutton', { name: 'Maximum budget (₹)' }),
      { target: { value: '5000000' } },
    );
    expect(usePlanningStore.getState().budget).toBe(5_000_000);
    expect(budget).toHaveAttribute(
      'aria-valuetext',
      formatINR(5_000_000, { compact: false }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole('region', { name: 'Spend / budget' }),
      ).toHaveTextContent(formatINR(5_000_000)),
    );
  });
  it('batches control changes into one settled request and keeps the previous table visible while only KPIs shimmer', async () => {
    const requests: PlanRequest[] = [];
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const body = (await request.json()) as PlanRequest;
        requests.push(body);
        // Store it like the API does, so later lookups of this plan succeed.
        const plan = mockPlan(body);
        plans.set(plan.plan_id, plan);
        return HttpResponse.json(plan, { status: 201 });
      }),
    );
    openStudio();
    const table = await ready();
    expect(requests).toHaveLength(1);
    fireEvent.change(
      screen.getByRole('spinbutton', { name: 'Maximum budget (₹)' }),
      { target: { value: '30000000' } },
    );
    fireEvent.change(screen.getByLabelText('Tail confidence α'), {
      target: { value: '0.99' },
    });
    fireEvent.change(screen.getByLabelText('Inventory kind'), {
      target: { value: 'hotel_room' },
    });
    for (const name of ['Risk appetite λ', 'Destination cap', 'Supplier cap'])
      fireEvent.keyDown(screen.getByRole('slider', { name }), {
        key: 'ArrowRight',
      });
    fireEvent.click(screen.getByLabelText('Goa'));
    expect(screen.getByRole('table', { name: 'Buy plan' })).toBe(table);
    expect(screen.getByLabelText('Optimizer KPIs')).toHaveAttribute(
      'aria-busy',
      'true',
    );
    expect(document.querySelectorAll('.optimizer-shimmer')).toHaveLength(6);
    await waitFor(() => expect(requests).toHaveLength(2));
    expect(requests[1]).toMatchObject({
      budget: 30_000_000,
      alpha: 0.99,
      risk_aversion: 0.55,
      max_destination_share: 0.3,
      max_supplier_share: 0.25,
      kinds: ['hotel_room'],
    });
    expect(requests[1]?.destination_ids).not.toContain('goa');
    await waitFor(() =>
      expect(screen.getByLabelText('Optimizer KPIs')).toHaveAttribute(
        'aria-busy',
        'false',
      ),
    );
    expect(screen.getByRole('table', { name: 'Buy plan' })).not.toBe(table);
  });
  it('runs exact and frontier jobs through MSW, then renders the exact badge, deltas, risk and shared export table', async () => {
    const user = userEvent.setup();
    openStudio();
    await ready();
    await user.click(
      screen.getByRole('button', { name: 'Run exact optimization' }),
    );
    const progress = await screen.findByRole('region', {
      name: 'Exact optimization',
    });
    expect(within(progress).getByRole('progressbar')).toBeInTheDocument();
    expect(
      within(progress).getByRole('button', { name: 'Cancel' }),
    ).toBeEnabled();
    await user.click(screen.getByRole('button', { name: 'Compute frontier' }));
    expect(
      await screen.findByRole('region', { name: 'Frontier computation' }),
    ).toBeInTheDocument();
    await waitFor(
      () =>
        expect(progress).toHaveTextContent(
          /Building scenarios|Solving portfolio/,
        ),
      { timeout: 2500 },
    );
    await screen.findByText('Exact · risk-aware', {}, { timeout: 6000 });
    expect(
      screen.getByRole('region', { name: 'Exact plan changes' }),
    ).toHaveTextContent('Profit Δ');
    expect(
      screen.getByRole('region', { name: 'Exact plan changes' }),
    ).toHaveTextContent('CVaR Δ');
    const exact = mockPlan({ budget: 50_000_000, mode: 'exact' });
    expect(
      screen.getByRole('region', { name: 'Tail loss (CVaR₉₅)' }),
    ).toHaveTextContent(formatINR(exact.metrics.cvar_95));
    expect(screen.getByRole('region', { name: 'P(loss)' })).toHaveTextContent(
      formatPct(exact.metrics.prob_loss),
    );
    expect(screen.getByRole('table', { name: 'Buy plan' })).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Export CSV' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole(
        'img',
        { name: /Efficient frontier: CVaR/ },
        { timeout: 2000 },
      ),
    ).toBeInTheDocument();
    const exactTable = screen.getByRole('table', { name: 'Buy plan' });
    fireEvent.change(
      screen.getByRole('spinbutton', { name: 'Maximum budget (₹)' }),
      { target: { value: '25000000' } },
    );
    expect(screen.getByRole('table', { name: 'Buy plan' })).toBe(exactTable);
    await waitFor(() =>
      expect(screen.getByText('Fast estimate')).toBeInTheDocument(),
    );
    expect(screen.getByRole('table', { name: 'Buy plan' })).not.toBe(
      exactTable,
    );
  }, 12000);
  it('cancels an exact job and retains the fast plan', async () => {
    const user = userEvent.setup();
    openStudio();
    const table = await ready();
    await user.click(
      screen.getByRole('button', { name: 'Run exact optimization' }),
    );
    const progress = await screen.findByRole('region', {
      name: 'Exact optimization',
    });
    await user.click(within(progress).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(progress).toHaveTextContent('cancelled'));
    expect(screen.getByText('Fast estimate')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Buy plan' })).toBe(table);
    expect(
      screen.queryByRole('region', { name: 'Exact plan changes' }),
    ).not.toBeInTheDocument();
  });
  it('keeps a late exact result from replacing a newer budget estimate', async () => {
    let now = Date.now();
    vi.spyOn(Date, 'now').mockImplementation(() => now);
    const user = userEvent.setup();
    openStudio();
    await ready();
    await user.click(
      screen.getByRole('button', { name: 'Run exact optimization' }),
    );
    const progress = await screen.findByRole('region', {
      name: 'Exact optimization',
    });
    fireEvent.change(
      screen.getByRole('spinbutton', { name: 'Maximum budget (₹)' }),
      { target: { value: '25000000' } },
    );
    await waitFor(() =>
      expect(
        screen.getByRole('region', { name: 'Spend / budget' }),
      ).toHaveTextContent(formatINR(25_000_000)),
    );
    act(() => {
      now += 5000;
    });
    await waitFor(() => expect(progress).toHaveTextContent('succeeded'), {
      timeout: 2000,
    });
    expect(screen.getByText('Fast estimate')).toBeInTheDocument();
    expect(screen.queryByText('Exact · risk-aware')).not.toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Spend / budget' }),
    ).toHaveTextContent(formatINR(25_000_000));
  });
  it('keeps the last plan on rejected inputs and blocks both submissions while budget is invalid', async () => {
    openStudio();
    const table = await ready();
    const input = screen.getByRole('spinbutton', {
      name: 'Maximum budget (₹)',
    });
    fireEvent.change(input, { target: { value: '0' } });
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(
      screen.getByRole('button', { name: 'Run exact optimization' }),
    ).toBeDisabled();
    expect(
      screen.getByRole('button', { name: 'Compute frontier' }),
    ).toBeDisabled();
    expect(screen.getByRole('table', { name: 'Buy plan' })).toBe(table);

    server.use(
      http.post('*/api/v1/plans', () =>
        HttpResponse.json(
          {
            type: 'about:blank',
            title: 'Unprocessable Entity',
            status: 422,
            detail: 'Request validation failed.',
            errors: [
              {
                loc: ['body', 'budget'],
                msg: 'The requested budget is unavailable.',
              },
            ],
          },
          { status: 422 },
        ),
      ),
    );
    fireEvent.change(input, { target: { value: '30000000' } });
    await screen.findByText('The requested budget is unavailable.');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('table', { name: 'Buy plan' })).toBe(table);
    expect(
      screen.getByRole('button', { name: 'Compute frontier' }),
    ).toBeDisabled();
  });

  it('shows problem details with retry and renders an honest empty plan', async () => {
    const user = userEvent.setup();
    server.use(
      http.post('*/api/v1/plans', () =>
        problem(503, 'Inventory unavailable', 'Reload the catalog and retry.'),
      ),
    );
    openStudio();
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Inventory unavailable');
    expect(alert).toHaveTextContent('Reload the catalog and retry.');
    server.resetHandlers();
    await user.click(within(alert).getByRole('button', { name: 'Retry' }));
    await ready();
    await user.click(screen.getByLabelText('All destinations'));
    await screen.findByText('No inventory fits these constraints');
    expect(
      screen.queryByRole('table', { name: 'Buy plan' }),
    ).not.toBeInTheDocument();
  });
});
