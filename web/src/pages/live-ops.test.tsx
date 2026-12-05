import { StrictMode } from 'react';
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from '@tanstack/react-router';
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import type { PlanResponse } from '@/api/types';
import { ThemeProvider } from '@/app/theme-provider';
import { mockPlan } from '@/mocks/fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import {
  addWeeks,
  createSimulation,
  sessions,
} from '@/mocks/operations-fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { formatINR, formatNumber, formatPct } from '@/lib/format';
import * as csv from '@/lib/csv';
import LiveOps from './live-ops';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openLive(
  cached: PlanResponse[] = [mockPlan({ budget: 50_000_000 })],
  sessionId?: string,
) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  cached.forEach((plan, index) => {
    plans.set(plan.plan_id, plan);
    cache.setQueryData(['plan', plan.plan_id], plan, { updatedAt: index + 1 });
  });
  const rootRoute = createRootRoute();
  const route = createRoute({
    getParentRoute: () => rootRoute,
    path: '/app/live-ops',
    component: LiveOps,
    validateSearch: (search: Record<string, unknown>) => ({
      session: typeof search.session === 'string' ? search.session : undefined,
      plan: typeof search.plan === 'string' ? search.plan : undefined,
    }),
  });
  const router = createRouter({
    routeTree: rootRoute.addChildren([route]),
    history: createMemoryHistory({
      initialEntries: [
        '/app/live-ops' + (sessionId ? '?session=' + sessionId : ''),
      ],
    }),
  });
  const view = render(
    <QueryClientProvider client={cache}>
      <StrictMode>
        <ThemeProvider>
          <RouterProvider router={router} />
        </ThemeProvider>
      </StrictMode>
    </QueryClientProvider>,
  );
  return Object.assign(cache, { router, unmount: view.unmount });
}
async function start() {
  await userEvent.click(
    await screen.findByRole('button', { name: 'Start session' }),
  );
  await screen.findByRole('heading', { name: /Week 1 of 18/ });
  await screen.findByRole('heading', { name: 'No alerts yet' });
}
async function seek(week: number) {
  fireEvent.change(screen.getByRole('slider', { name: 'Simulation week' }), {
    target: { value: week - 1 },
  });
  await screen.findByRole('heading', {
    name: new RegExp(`Week ${week} of 18`),
  });
}
describe('Live Operations', () => {
  it('reconciles Ledger totals with the session KPIs and refreshes filtered rows and CSV after a clock advance and action', async () => {
    const view = openLive();
    await start();
    const readLedger = vi.spyOn(api, 'simLedger');
    const download = vi
      .spyOn(csv, 'downloadCsv')
      .mockImplementation(() => undefined);
    await userEvent.click(screen.getByRole('tab', { name: 'Ledger' }));
    const table = () =>
      screen.getByRole('table', { name: 'Inventory movements' });
    const totalsCells = () =>
      within(
        within(table()).getByRole('row', { name: /Session totals/ }),
      ).getAllByRole('cell');
    await screen.findByRole('table', { name: 'Inventory movements' });
    const id = view.router.state.location.search.session!;
    const initialSold = totalsCells()[2]!.textContent;
    await seek(6);
    await waitFor(() =>
      expect(totalsCells()[2]).not.toHaveTextContent(initialSold),
    );
    const advanced = await api.simLedger(id);
    expect(advanced.version).toBe(5);
    expect(
      within(table()).getAllByText(
        'Earlier cancellation events were not tagged with a travel week.',
      ).length,
    ).toBeGreaterThan(0);
    expect(totalsCells()[2]).toHaveTextContent(
      formatNumber(advanced.totals.sold_units),
    );
    expect(
      screen.getByRole('region', { name: 'Units sold' }),
    ).toHaveTextContent(formatNumber(advanced.totals.sold_units));
    expect(totalsCells()[9]).toHaveTextContent(
      formatNumber(advanced.totals.projected_unsold_units),
    );
    expect(
      screen.getByRole('region', { name: 'Projected unsold' }),
    ).toHaveTextContent(formatNumber(advanced.totals.projected_unsold_units));
    expect(totalsCells()[12]).toHaveTextContent(
      formatINR(advanced.totals.profit_inr),
    );
    const profit = screen.getByRole('region', { name: 'Realized profit' });
    expect(profit).toHaveTextContent(formatINR(advanced.totals.profit_inr));
    expect(totalsCells()[13]).toHaveTextContent(
      formatINR(advanced.totals.static_plan_profit),
    );
    expect(profit).toHaveTextContent(
      formatINR(advanced.totals.static_plan_profit),
    );
    expect(totalsCells()[14]).toHaveTextContent(
      formatPct(advanced.totals.sell_through_to_date),
    );
    expect(
      screen.getByRole('region', { name: 'Sell-through to date' }),
    ).toHaveTextContent(formatPct(advanced.totals.sell_through_to_date));

    const line = advanced.rows[0]!;
    const allRows = within(table()).getAllByRole('row').length;
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Supplier' }),
      line.supplier_id,
    );
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Inventory kind' }),
      line.kind,
    );
    expect(within(table()).getAllByRole('row').length).toBeLessThan(allRows);
    await userEvent.click(
      screen.getByRole('button', { name: 'Download ledger CSV' }),
    );
    const [filename, content] = download.mock.lastCall!;
    const filteredRows = advanced.rows.filter(
      (row) => row.supplier_id === line.supplier_id && row.kind === line.kind,
    );
    expect(filename).toBe('optivoyage-ledger-' + id + '.csv');
    expect(content).toContain('"Cancellation reason"');
    expect(content).toContain('"Session totals"');
    expect(content).toContain(',' + advanced.totals.profit_inr + ',');
    expect(content).toContain(
      '"' + line.product_id + '","' + line.travel_week + '"',
    );
    expect(content.split('\r\n')).toHaveLength(filteredRows.length + 6);

    const requests = readLedger.mock.calls.length;
    await userEvent.click(screen.getByRole('tab', { name: 'Operations' }));
    await userEvent.click(
      await screen.findByRole('button', { name: /^Preview release for/ }),
    );
    await userEvent.click(
      await screen.findByRole('button', { name: /^Apply release for/ }),
    );
    await screen.findByText('Action applied to inventory.');
    await userEvent.click(screen.getByRole('tab', { name: 'Ledger' }));
    await screen.findByRole('table', { name: 'Inventory movements' });
    expect(readLedger.mock.calls.length).toBeGreaterThan(requests);
    const updated = await api.simLedger(id);
    expect(updated.version).toBe(advanced.version + 1);
    expect(updated.totals.released_units).toBeGreaterThan(
      advanced.totals.released_units,
    );
    expect(totalsCells()[4]).toHaveTextContent(
      formatNumber(updated.totals.released_units),
    );
  });
  it('restores the exact session and its original plan from the URL after a reload', async () => {
    const plan = mockPlan({ budget: 25_000_000 });
    plans.set(plan.plan_id, plan);
    const saved = createSimulation(plan);
    await api.advanceSimSession(saved.session_id, 8);
    const create = vi.spyOn(api, 'createSimSession');
    const view = openLive([], saved.session_id);
    await screen.findByRole('heading', { name: /Week 9 of 18/ });
    expect(await screen.findByRole('combobox', { name: 'Plan' })).toHaveValue(
      plan.plan_id,
    );
    expect(create).not.toHaveBeenCalled();
    expect(view.router.state.location.search).toEqual({
      plan: plan.plan_id,
      session: saved.session_id,
    });
    expect(await screen.findByText(/Historical alert/)).toBeInTheDocument();
    await screen.findByRole('list', { name: 'Simulation events' });
    view.unmount();
    openLive([], saved.session_id);
    await screen.findByRole('heading', { name: /Week 9 of 18/ });
    expect(create).not.toHaveBeenCalled();
  });
  it('drops a restored session whose plan is missing and offers a new session', async () => {
    const expired = mockPlan({ budget: 25_000_000 });
    const saved = createSimulation(expired);
    const { router } = openLive([], saved.session_id);
    await screen.findByRole('button', { name: 'Start session' });
    expect(router.state.location.search.session).toBeUndefined();
    expect(router.state.location.search.plan).toEqual(expect.any(String));
    expect(router.state.location.search.plan).not.toBe(expired.plan_id);
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
  });

  it('advances in bounded batches to completion and retains the session URL', async () => {
    const advance = vi.spyOn(api, 'advanceSimSession');
    const view = openLive();
    await start();
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance to end' }),
    );
    await screen.findByText('Session complete');
    expect(advance.mock.calls.map((call) => call[1])).toEqual([8, 8, 1]);
    expect(
      screen.getByRole('button', { name: 'Advance to end' }),
    ).toBeDisabled();
    expect(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    ).toBeDisabled();
    expect(view.router.state.location.search.session).toMatch(/^sim-/);
    expect(
      within(
        await screen.findByRole('list', { name: 'Simulation events' }),
      ).getAllByRole('listitem').length,
    ).toBeGreaterThan(0);
  });
  it('submits an editable reprice multiplier, rejects invalid values, and refreshes pickup', async () => {
    const apply = vi.spyOn(api, 'applySimAction');
    const pickup = vi.spyOn(api, 'simPickup');
    openLive();
    await start();
    await seek(6);
    const state = [...sessions.values()][0]!;
    state.alerts[0]!.recommended_action = 'reprice';
    state.alerts[0]!.week = addWeeks(state.session.current_week, 1);
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    await screen.findByRole('heading', { name: /Week 7 of 18/ });
    const input = await screen.findByRole('spinbutton', {
      name: /Price multiplier for/,
    });
    const accept = screen.getByRole('button', { name: /^Preview reprice/ });
    fireEvent.change(input, { target: { value: '2' } });
    expect(accept).toBeDisabled();
    fireEvent.change(input, { target: { value: '0.9' } });
    const previous = pickup.mock.calls.length;
    await userEvent.click(accept);
    const preview = await screen.findByRole('region', {
      name: /^Preview for reprice/,
    });
    expect(preview).toHaveTextContent('nothing has been applied yet');
    expect(preview).toHaveTextContent('Projected profit');
    expect(apply).toHaveBeenCalledWith(
      state.session.session_id,
      expect.objectContaining({
        action: 'reprice',
        parameters: { price_multiplier: 0.9 },
        dry_run: true,
      }),
    );
    await userEvent.click(
      screen.getByRole('button', { name: /^Apply reprice/ }),
    );
    await screen.findByText('Action applied to inventory.');
    expect(apply).toHaveBeenLastCalledWith(
      state.session.session_id,
      expect.objectContaining({
        action: 'reprice',
        parameters: { price_multiplier: 0.9 },
        dry_run: false,
        expected_version: expect.any(Number) as number,
      }),
      expect.any(String),
    );
    await waitFor(() =>
      expect(pickup.mock.calls.length).toBeGreaterThan(previous),
    );
  });
  it.each([404, 422])(
    'shows a saved-session %s problem without starting a replacement',
    async (status) => {
      server.use(
        http.get('*/api/v1/sim/sessions/:session_id', () =>
          problem(status, 'Session unavailable', 'Choose another plan.'),
        ),
      );
      const create = vi.spyOn(api, 'createSimSession');
      const view = openLive([], 'missing-session');
      expect(await screen.findByRole('alert')).toHaveTextContent(
        'Choose another plan.',
      );
      expect(create).not.toHaveBeenCalled();
      await userEvent.click(
        screen.getByRole('button', { name: 'Choose a plan' }),
      );
      await screen.findByRole('button', { name: 'Start session' });
      expect(view.router.state.location.search.session).toBeUndefined();
    },
  );
  it('shows a moved-on notice instead of re-applying when an action is stale', async () => {
    openLive();
    await start();
    await seek(6);
    await userEvent.click(
      await screen.findByRole('button', { name: /^Preview release for/ }),
    );
    await screen.findByRole('region', { name: /^Preview for release/ });
    const apply = vi.spyOn(api, 'applySimAction');
    server.use(
      http.post(
        '*/api/v1/sim/sessions/:session_id/actions',
        () => problem(409, 'Conflict', 'The session has moved on.'),
        { once: true },
      ),
    );
    await userEvent.click(
      screen.getByRole('button', { name: /^Apply release for/ }),
    );
    expect(
      await screen.findByText(/The session moved on; review the updated state/),
    ).toHaveAttribute('role', 'alert');
    expect(
      screen.queryByRole('button', { name: 'Retry action' }),
    ).not.toBeInTheDocument();
    expect(apply).toHaveBeenCalledTimes(1);
  });
  it('refreshes a concurrent finished session on an advance conflict', async () => {
    openLive();
    await start();
    const state = [...sessions.values()][0]!;
    state.session.status = 'finished';
    state.session.current_week = state.session.end_week;
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    await screen.findByText('Session complete');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Simulation session already finished',
    );
    expect(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    ).toBeDisabled();
  });

  it.each(['current-budget plan', 'cached plan'])(
    'does not log render errors while loading a %s and starting a session',
    async (source) => {
      const errors = vi.spyOn(console, 'error').mockImplementation(() => {});
      openLive(
        source === 'cached plan' ? [mockPlan({ budget: 50_000_000 })] : [],
      );
      await start();
      await screen.findByRole('img', {
        name: 'Booking pickup and forecast bands',
      });
      expect(errors).not.toHaveBeenCalled();
    },
  );
  it('starts from the latest cached plan and updates all KPIs directly from an accepted action response', async () => {
    const older = mockPlan({ budget: 25_000_000 });
    const latest = mockPlan({ budget: 50_000_000, mode: 'exact' });
    const create = vi.spyOn(api, 'createSimSession');
    const apply = vi.spyOn(api, 'applySimAction');
    openLive([older, latest]);
    expect(await screen.findByRole('combobox', { name: 'Plan' })).toHaveValue(
      latest.plan_id,
    );
    await start();
    expect(create).toHaveBeenCalledWith({
      plan_id: latest.plan_id,
      seed: 42,
      start_week: null,
    });
    await seek(6);
    const accept = await screen.findByRole('button', {
      name: /^Preview release for/,
    });
    const kpis = {
      realized_profit: 7_654_321,
      static_plan_profit: 1_000_000,
      realized_revenue: 12_000_000,
      units_sold: 1234,
      sell_through_to_date: 0.678,
      units_unsold_projected: 98,
    };
    server.use(
      http.post(
        '*/api/v1/sim/sessions/:session_id/actions',
        async ({ request }) => {
          const body = (await request.json()) as {
            alert_id: string;
            dry_run: boolean;
            expected_version: number | null;
          };
          return HttpResponse.json({
            alert_id: body.alert_id,
            action: 'release',
            applied: !body.dry_run,
            dry_run: body.dry_run,
            version: (body.expected_version ?? 0) + (body.dry_run ? 0 : 1),
            budget_policy: 'plan_budget',
            deltas: {
              cash: 111,
              spend: 0,
              exposure: -50,
              inventory: -2,
              projected_profit: 111,
            },
            expected_impact: 111,
            message: body.dry_run ? 'Release preview.' : 'Inventory released.',
            kpis,
          });
        },
      ),
    );
    await userEvent.click(accept);
    await screen.findByText('Release preview.');
    await userEvent.click(
      screen.getByRole('button', { name: /^Apply release for/ }),
    );
    await screen.findByText('Inventory released.');
    expect(
      screen.getByRole('region', { name: 'Realized profit' }),
    ).toHaveTextContent(formatINR(kpis.realized_profit));
    expect(
      screen.getByRole('region', { name: 'Realized profit' }),
    ).toHaveTextContent(
      formatINR(kpis.realized_profit - kpis.static_plan_profit),
    );
    expect(
      screen.getByRole('region', { name: 'Units sold' }),
    ).toHaveTextContent(formatNumber(kpis.units_sold));
    expect(
      screen.getByRole('region', { name: 'Sell-through to date' }),
    ).toHaveTextContent(formatPct(kpis.sell_through_to_date));
    expect(
      screen.getByRole('region', { name: 'Projected unsold' }),
    ).toHaveTextContent(formatNumber(kpis.units_unsold_projected));
    expect(apply).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({ action: 'release', parameters: null }),
    );
  });
  it('dismisses with hold, updates history, prevents rewinding and clears the session when changing plans', async () => {
    const plan = mockPlan({ budget: 50_000_000 });
    const other = mockPlan({ budget: 25_000_000 });
    const create = vi.spyOn(api, 'createSimSession');
    openLive([other, plan]);
    await start();
    await seek(6);
    const dismiss = await screen.findByRole('button', {
      name: /^Dismiss alert/,
    });
    const before = screen.getByRole('region', {
      name: 'Realized profit',
    }).textContent;
    await userEvent.click(dismiss);
    await screen.findByText('dismissed');
    expect(
      screen.getByRole('region', { name: 'Realized profit' }).textContent,
    ).toBe(before);
    expect(
      await screen.findByText('Recommendation dismissed; hold inventory.'),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('slider', { name: 'Simulation week' }),
    ).toHaveAttribute('min', '5');
    expect(create).toHaveBeenCalledTimes(1);
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    await screen.findByRole('heading', { name: /Week 7 of 18/ });
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Plan' }),
      other.plan_id,
    );
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();
    expect(
      await screen.findByRole('button', { name: 'Start session' }),
    ).toBeInTheDocument();
  });
  it('autoplays to the final week and stops sending advances', async () => {
    const advance = vi.spyOn(api, 'advanceSimSession');
    openLive();
    await start();
    await seek(17);
    const count = advance.mock.calls.length;
    await userEvent.click(screen.getByRole('button', { name: 'Play' }));
    await screen.findByText('Session complete', {}, { timeout: 3000 });
    expect(advance).toHaveBeenCalledTimes(count + 1);
    expect(screen.getByRole('button', { name: 'Play' })).toBeDisabled();
    expect(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    ).toBeDisabled();
    await new Promise((resolve) => setTimeout(resolve, 1600));
    expect(advance).toHaveBeenCalledTimes(count + 1);
  });
  it('disables autoplay for reduced motion but still supports manual stepping', async () => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    vi.spyOn(window, 'matchMedia').mockReturnValue({ ...media, matches: true });
    openLive();
    await start();
    expect(screen.getByRole('button', { name: 'Play' })).toBeDisabled();
    expect(screen.getByText(/Reduced motion is enabled/)).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    await screen.findByRole('heading', { name: /Week 2 of 18/ });
  });
  it('treats the server opening the start week without moving the clock as progress', async () => {
    const advance = vi.spyOn(api, 'advanceSimSession');
    // The server's first advance reveals the start week and only raises the version.
    server.use(
      http.post(
        '*/api/v1/sim/sessions/:session_id/advance',
        ({ params }) => {
          const state = sessions.get(String(params.session_id))!;
          state.session.version++;
          return HttpResponse.json(structuredClone(state.session));
        },
        { once: true },
      ),
    );
    openLive();
    await start();
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    await screen.findByRole('heading', { name: /Week 2 of 18/ });
    expect(advance.mock.calls.map((call) => [call[1], call[2]])).toEqual([
      [1, 0],
      [1, 1],
    ]);
    expect(screen.queryByText(/did not advance/)).not.toBeInTheDocument();
  });
  it('still reports a clock that does not move once the session is open', async () => {
    openLive();
    await start();
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    await screen.findByRole('heading', { name: /Week 2 of 18/ });
    server.use(
      http.post(
        '*/api/v1/sim/sessions/:session_id/advance',
        ({ params }) => {
          const state = sessions.get(String(params.session_id))!;
          state.session.version++;
          return HttpResponse.json(structuredClone(state.session));
        },
        { once: true },
      ),
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The simulation clock did not advance.',
    );
  });
  it('shows errors for starting, advancing, accepting actions and loading pickup, with retry controls', async () => {
    server.use(
      http.post(
        '*/api/v1/sim/sessions',
        () => problem(503, 'Unavailable', 'Session retry.'),
        { once: true },
      ),
    );
    openLive();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Start session' }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Session retry.',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry simulation' }),
    );
    await screen.findByRole('heading', { name: /Week 1 of 18/ });
    server.use(
      http.post(
        '*/api/v1/sim/sessions/:session_id/advance',
        () => problem(503, 'Unavailable', 'Advance retry.'),
        { once: true },
      ),
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Advance 1 week' }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Advance retry.',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry simulation' }),
    );
    await screen.findByRole('heading', { name: /Week 2 of 18/ });
    server.use(
      http.get(
        '*/api/v1/sim/sessions/:session_id/pickup',
        () => problem(503, 'Unavailable', 'Pickup retry.'),
        { once: true },
      ),
    );
    await seek(6);
    await screen.findByText('Pickup retry.');
    await userEvent.click(screen.getByRole('button', { name: 'Retry pickup' }));
    await waitFor(() =>
      expect(screen.queryByText('Pickup retry.')).not.toBeInTheDocument(),
    );
    await userEvent.click(
      await screen.findByRole('button', { name: /^Preview release for/ }),
    );
    await screen.findByRole('region', { name: /^Preview for release/ });
    server.use(
      http.post(
        '*/api/v1/sim/sessions/:session_id/actions',
        () => problem(503, 'Unavailable', 'Action retry.'),
        { once: true },
      ),
    );
    await userEvent.click(
      screen.getByRole('button', { name: /^Apply release for/ }),
    );
    await screen.findByText('Action retry.');
    await userEvent.click(screen.getByRole('button', { name: 'Retry action' }));
    await screen.findByText('Action applied to inventory.');
    expect(
      within(screen.getByRole('list', { name: 'Simulation events' })).getByText(
        'release accepted.',
      ),
    ).toBeInTheDocument();
  });
  it('handles empty inventory and empty pickup observations', async () => {
    const empty = mockPlan({ budget: 50_000_000, destination_ids: [] });
    const cache = openLive([empty]);
    await screen.findByRole('heading', { name: 'No inventory to operate' });
    expect(
      screen.queryByRole('button', { name: 'Start session' }),
    ).not.toBeInTheDocument();
    const plan = mockPlan({ budget: 50_000_000 });
    plans.set(plan.plan_id, plan);
    server.use(
      http.get('*/api/v1/sim/sessions/:session_id/pickup', () =>
        HttpResponse.json({ weeks: [] }),
      ),
    );
    cache.setQueryData(['plan', plan.plan_id], plan);
    await screen.findByRole('option', {
      name: new RegExp('#' + plan.plan_id.slice(0, 6)),
    });
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Plan' }),
      plan.plan_id,
    );
    await start();
    await screen.findByRole('heading', { name: 'No pickup observations' });
  });
});
