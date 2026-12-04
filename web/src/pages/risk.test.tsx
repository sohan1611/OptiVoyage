import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { toast } from 'sonner';
import { readPlanLibrary, rememberPlan } from '@/lib/plan-library';
import { api } from '@/api/client';
import { usePlanningStore } from '@/api/planning-store';
import type { PlanResponse } from '@/api/types';
import { renderWorkspace } from '@/test/render-workspace';
import { mockPlan } from '@/mocks/fixtures';
import { mockRisk } from '@/mocks/analysis-fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { formatINR } from '@/lib/format';
import Risk from './risk';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openRisk(cached: PlanResponse[] = [], search = '') {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  cached.forEach((plan, index) => {
    plans.set(plan.plan_id, plan);
    cache.setQueryData(
      index % 2 ? ['fast-plan', String(index)] : ['plan', plan.plan_id],
      plan,
      { updatedAt: index + 1 },
    );
  });
  return renderWorkspace('/app/risk', Risk, cache, search);
}
const simulate = async () => {
  await userEvent.click(
    await screen.findByRole('button', { name: 'Simulate 10,000 scenarios' }),
  );
};

describe('Risk Lab', () => {
  it('creates a fast plan for the shared budget when the cache is empty and simulates its baseline', async () => {
    usePlanningStore.setState({ budget: 25_000_000 });
    const create = vi.spyOn(api, 'fastPlan');
    const run = vi.spyOn(api, 'simulateRisk');
    openRisk();
    expect(
      await screen.findByRole('status', { name: 'Loading plan' }),
    ).toBeInTheDocument();
    await simulate();
    await screen.findByRole('heading', { name: 'P&L distribution' });
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ budget: 25_000_000 }),
      expect.any(AbortSignal),
    );
    expect(run).toHaveBeenCalledWith(
      expect.objectContaining({ n_scenarios: 10000, seed: 42, stress_ids: [] }),
    );
    expect(
      screen.getByRole('region', { name: 'Expected profit' }),
    ).toHaveTextContent(
      formatINR(mockPlan({ budget: 25_000_000 }).metrics.expected_profit),
    );
    expect(
      screen.getByRole('table', { name: 'Risk by destination' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Baseline simulation/)).toBeInTheDocument();
  });
  it('drops a missing selection and its cached estimate, then selects an available plan', async () => {
    const valid = mockPlan({ budget: 25_000_000 });
    const expired = mockPlan({ budget: 50_000_000 });
    rememberPlan(expired.plan_id);
    const notice = vi.spyOn(toast, 'info');
    server.use(
      http.get(`*/api/v1/plans/${expired.plan_id}`, () =>
        problem(404, 'Not Found', `Unknown plan: ${expired.plan_id}`),
      ),
    );
    const { history } = openRisk([valid, expired], `?plan=${expired.plan_id}`);
    await waitFor(() =>
      expect(new URLSearchParams(history.location.search).get('plan')).toBe(
        valid.plan_id,
      ),
    );
    expect(screen.getByRole('combobox', { name: 'Plan' })).toHaveValue(
      valid.plan_id,
    );
    expect(
      screen.queryByRole('option', { name: new RegExp(expired.plan_id) }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
    expect(readPlanLibrary().map(({ id }) => id)).not.toContain(
      expired.plan_id,
    );
    expect(notice).toHaveBeenCalledWith(
      'That plan is no longer on the server',
      expect.objectContaining({ id: 'missing-plan' }),
    );
  });

  it('recovers when the server drops the displayed plan before simulation', async () => {
    const expired = mockPlan({ budget: 50_000_000 });
    const { history } = openRisk([expired], `?plan=${expired.plan_id}`);
    const create = vi.spyOn(api, 'fastPlan');
    const notice = vi.spyOn(toast, 'info');
    server.use(
      http.post(
        '*/api/v1/risk/simulate',
        () => {
          plans.delete(expired.plan_id);
          return problem(404, 'Not Found', `Unknown plan: ${expired.plan_id}`);
        },
        { once: true },
      ),
    );
    await simulate();
    await waitFor(() => expect(notice).toHaveBeenCalled());
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(
      await screen.findByRole('button', { name: 'Simulate 10,000 scenarios' }),
    ).toBeEnabled();
    expect(new URLSearchParams(history.location.search).get('plan')).toEqual(
      expect.any(String),
    );
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
  });

  it('shows spend concentration against both plan caps with a warning only for the higher share', async () => {
    const baseline = mockPlan({ budget: 25_000_000 });
    const [a, b] = baseline.lines;
    const plan = mockPlan({
      budget: 25_000_000,
      max_destination_share: 0.25,
      max_supplier_share: 0.2,
      include_offer_ids: [a!.offer_id, b!.offer_id],
      exclude_offer_ids: [b!.offer_id],
      locked_quantities: { [a!.offer_id]: a!.lot_size },
    });
    const report = {
      ...mockRisk(plan, {
        plan_id: plan.plan_id,
        n_scenarios: 10_000,
        seed: 42,
        stress_ids: [],
      }),
      largest_destination_spend_share: 0.36,
      largest_supplier_spend_share: 0.17,
    };
    server.use(
      http.post('*/api/v1/risk/simulate', () => HttpResponse.json(report)),
    );
    openRisk([plan]);
    await simulate();
    await screen.findByRole('heading', { name: 'Spend concentration' });
    expect(
      screen.getByText('Shortlist 2 · Exclusions 1 · Locks 1'),
    ).toBeVisible();
    expect(screen.getByRole('combobox', { name: 'Plan' })).toHaveValue(
      plan.plan_id,
    );
    const destination = screen.getByText(
      'Largest destination share',
    ).parentElement;
    const supplier = screen.getByText('Largest supplier share').parentElement;
    expect(destination).toHaveTextContent('36.0%');
    expect(destination).toHaveTextContent('Plan cap 25.0%');
    expect(destination).toHaveTextContent(
      'Share of spend above the plan cap percentage',
    );
    expect(supplier).toHaveTextContent('17.0%');
    expect(supplier).toHaveTextContent('Plan cap 20.0%');
    expect(supplier).not.toHaveTextContent('Share of spend above');
  });
  it('defaults to the newest cached plan, sends selected stress IDs, and clears results when plan or shocks change', async () => {
    const older = mockPlan({ budget: 25_000_000 });
    const latest = mockPlan({
      budget: 50_000_000,
      mode: 'exact',
      risk_aversion: 1,
    });
    const create = vi.spyOn(api, 'fastPlan');
    const run = vi.spyOn(api, 'simulateRisk');
    openRisk([older, latest]);
    expect(await screen.findByRole('combobox', { name: 'Plan' })).toHaveValue(
      latest.plan_id,
    );
    await userEvent.click(
      await screen.findByRole('checkbox', { name: /Competitor price war/ }),
    );
    await userEvent.click(
      screen.getByRole('checkbox', { name: /Adverse FX move/ }),
    );
    await simulate();
    const table = await screen.findByRole('table', { name: 'Stress results' });
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(run).toHaveBeenLastCalledWith({
      plan_id: latest.plan_id,
      n_scenarios: 10000,
      seed: 42,
      stress_ids: ['fx-move', 'price-war'],
    });
    expect(create).not.toHaveBeenCalled();
    const link = screen.getByRole('link', { name: 'Re-optimize under stress' });
    const url = new URL(link.getAttribute('href')!, 'http://localhost');
    expect(url.pathname).toBe('/app/optimizer');
    expect(Number(url.searchParams.get('risk_aversion'))).toBeGreaterThan(
      latest.request.risk_aversion,
    );
    expect(url.searchParams.get('budget')).toBe(String(latest.request.budget));
    await userEvent.click(
      screen.getByRole('checkbox', { name: /Adverse FX move/ }),
    );
    expect(
      screen.queryByRole('table', { name: 'Stress results' }),
    ).not.toBeInTheDocument();
    await simulate();
    await screen.findByRole('table', { name: 'Stress results' });
    expect(run).toHaveBeenLastCalledWith(
      expect.objectContaining({ stress_ids: ['price-war'] }),
    );
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Plan' }),
      older.plan_id,
    );
    expect(
      screen.queryByRole('heading', { name: 'P&L distribution' }),
    ).not.toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByRole('checkbox', { name: /Competitor price war/ }),
      ).not.toBeChecked(),
    );
  });
  it('retries simulation and stress-list failures and handles an empty stress catalog', async () => {
    server.use(
      http.get(
        '*/api/v1/risk/stress-tests',
        () => problem(503, 'Unavailable', 'Stress catalog retry.'),
        { once: true },
      ),
      http.post(
        '*/api/v1/risk/simulate',
        () => problem(503, 'Unavailable', 'Simulation retry.'),
        { once: true },
      ),
    );
    openRisk([mockPlan({ budget: 50_000_000 })]);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Stress catalog retry.',
    );
    server.use(
      http.get('*/api/v1/risk/stress-tests', () => HttpResponse.json([])),
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry stress tests' }),
    );
    await screen.findByText(/No stress tests available/);
    await simulate();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Simulation retry.',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry risk simulation' }),
    );
    await screen.findByRole('heading', { name: 'P&L distribution' });
  });
  it('shows empty inventory and does not offer simulation', async () => {
    openRisk([mockPlan({ budget: 50_000_000, destination_ids: [] })]);
    expect(
      await screen.findByRole('heading', { name: 'No inventory to simulate' }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Simulate 10,000 scenarios' }),
    ).not.toBeInTheDocument();
  });
  it('shows explicit empty report sections', async () => {
    const plan = mockPlan({ budget: 50_000_000 });
    server.use(
      http.post('*/api/v1/risk/simulate', () =>
        HttpResponse.json({
          ...mockRisk(plan, {
            plan_id: plan.plan_id,
            n_scenarios: 10000,
            seed: 42,
            stress_ids: [],
          }),
          histogram: [],
          contributions: [],
          by_destination: [],
        }),
      ),
    );
    openRisk([plan]);
    await simulate();
    await screen.findByText(
      'No scenario distribution is available for this plan. Choose a plan with buy lines and run the simulation again.',
    );
    expect(
      screen.getByText(
        'No line risk contributions are available. Simulate a plan with buy lines to see their contribution.',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        'No destination exposure is available. Choose a plan with buy lines and run the simulation again.',
      ),
    ).toBeInTheDocument();
  });
  it('retries a missing initial plan', async () => {
    server.use(
      http.post(
        '*/api/v1/plans',
        () => problem(503, 'Unavailable', 'Plan retry.'),
        { once: true },
      ),
    );
    openRisk();
    expect(await screen.findByRole('alert')).toHaveTextContent('Plan retry.');
    await userEvent.click(screen.getByRole('button', { name: 'Retry plan' }));
    await screen.findByRole('button', { name: 'Simulate 10,000 scenarios' });
  });
});
