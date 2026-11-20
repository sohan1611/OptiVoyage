import { StrictMode } from 'react';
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
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { formatINR, formatNumber, formatPct } from '@/lib/format';
import LiveOps from './live-ops';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openLive(cached: PlanResponse[] = [mockPlan({ budget: 50_000_000 })]) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  cached.forEach((plan, index) => {
    plans.set(plan.plan_id, plan);
    cache.setQueryData(['plan', plan.plan_id], plan, { updatedAt: index + 1 });
  });
  render(
    <QueryClientProvider client={cache}>
      <StrictMode>
        <ThemeProvider>
          <LiveOps />
        </ThemeProvider>
      </StrictMode>
    </QueryClientProvider>,
  );
  return cache;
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
    expect(screen.getByRole('combobox', { name: 'Plan' })).toHaveValue(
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
      name: /^Accept release for/,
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
      http.post('*/api/v1/sim/sessions/:session_id/actions', () =>
        HttpResponse.json({
          alert_id: 'response-alert',
          action: 'release',
          applied: true,
          expected_impact: 111,
          message: 'Inventory released.',
          kpis,
        }),
      ),
    );
    await userEvent.click(accept);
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
  it('dismisses with hold, updates alerts and timeline, and resets when scrubbing backwards or changing plans', async () => {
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
    await seek(2);
    expect(create).toHaveBeenCalledTimes(2);
    await screen.findByRole('heading', { name: 'No alerts yet' });
    await userEvent.click(screen.getByRole('button', { name: 'Reset' }));
    await screen.findByRole('heading', { name: /Week 1 of 18/ });
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Plan' }),
      other.plan_id,
    );
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Start session' }),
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
    expect(screen.getByRole('button', { name: 'Step' })).toBeDisabled();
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
    await userEvent.click(screen.getByRole('button', { name: 'Step' }));
    await screen.findByRole('heading', { name: /Week 2 of 18/ });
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
      screen.getByRole('button', { name: 'Start session' }),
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
    await userEvent.click(screen.getByRole('button', { name: 'Step' }));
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
    server.use(
      http.post(
        '*/api/v1/sim/sessions/:session_id/actions',
        () => problem(503, 'Unavailable', 'Action retry.'),
        { once: true },
      ),
    );
    await userEvent.click(
      await screen.findByRole('button', { name: /^Accept release for/ }),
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
    await start();
    await screen.findByRole('heading', { name: 'No pickup observations' });
  });
});
