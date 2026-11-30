import { describe, expect, it, vi } from 'vitest';
import { api, client } from '@/api/client';
import {
  defaultBacktestRequest,
  mockBacktest,
  mockPickup,
  sessions,
  applyAction,
} from './operations-fixtures';

describe('operations mock contract', () => {
  it('defaults omitted backtest fields and replaces the seeded latest report', async () => {
    expect(await api.latestBacktest()).toEqual(
      mockBacktest(defaultBacktestRequest),
    );
    const accepted = await api.createBacktest({ budget: 25_000_000, seed: 42 });
    vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 5000);
    const job = await api.job(accepted.job_id);
    const report = await api.backtest(job.result_id!);
    expect(report.request).toEqual({
      ...defaultBacktestRequest,
      budget: 25_000_000,
    });
    expect(report.results.length).toBeGreaterThan(0);
  });
  it('validates reprice parameters and rejects historical alerts with conflict responses', async () => {
    const plan = await api.fastPlan({ budget: 50_000_000 });
    const session = await api.createSimSession({
      plan_id: plan.plan_id,
      seed: 42,
      start_week: null,
    });
    await api.advanceSimSession(session.session_id, 5);
    const state = sessions.get(session.session_id)!;
    const alert = state.alerts[0]!;
    alert.recommended_action = 'reprice';
    await expect(
      api.applySimAction(session.session_id, {
        alert_id: alert.alert_id,
        action: 'reprice',
        parameters: { price_multiplier: 2 },
      }),
    ).rejects.toMatchObject({ status: 422 });
    expect(alert.status).toBe('open');
    const result = await api.applySimAction(session.session_id, {
      alert_id: alert.alert_id,
      action: 'reprice',
      parameters: { price_multiplier: 0.95 },
    });
    expect(result.applied).toBe(true);
    expect(alert.status).toBe('accepted');
    await api.advanceSimSession(session.session_id, 3);
    const latest = state.alerts.at(-1)!;
    expect(latest.status).toBe('open');
    await api.advanceSimSession(session.session_id, 1);
    await expect(
      api.applySimAction(session.session_id, {
        alert_id: latest.alert_id,
        action: 'hold',
        parameters: null,
      }),
    ).rejects.toMatchObject({ status: 409 });
    expect(latest.status).toBe('open');
  });
  it('keeps seasonal profits, oracle ratios, CVaR and summaries consistent at equal budgets', () => {
    const report = mockBacktest(defaultBacktestRequest);
    expect(mockBacktest(defaultBacktestRequest)).toEqual(report);
    for (const season of defaultBacktestRequest.seasons) {
      const rows = report.results.filter((row) => row.season === season);
      const optimum = rows.find((row) => row.strategy === 'optivoyage')!;
      const oracle = rows.find((row) => row.strategy === 'oracle')!;
      expect(
        optimum.realized_profit / oracle.realized_profit,
      ).toBeGreaterThanOrEqual(0.75);
      expect(
        optimum.realized_profit / oracle.realized_profit,
      ).toBeLessThanOrEqual(0.85);
      for (const row of rows) {
        expect(row.spend).toBe(report.request.budget);
        expect(row.realized_roi).toBe(row.realized_profit / row.spend);
        if (
          row.strategy === 'naive_last_year' ||
          row.strategy === 'proportional'
        ) {
          expect(optimum.realized_profit).toBeGreaterThan(row.realized_profit);
          expect(optimum.cvar_95!).toBeLessThan(row.cvar_95!);
        }
      }
    }
    for (const row of report.summary) {
      expect(row.total_realized_profit).toBe(
        report.results
          .filter((result) => result.strategy === row.strategy)
          .reduce((sum, result) => sum + result.realized_profit, 0),
      );
    }
  });
  it('queues a backtest and retrieves the completed report by result ID and latest', async () => {
    const now = Date.now();
    vi.spyOn(Date, 'now').mockReturnValue(now);
    const request = { ...defaultBacktestRequest, budget: 25_000_000 };
    const accepted = await api.createBacktest(request);
    expect((await api.job(accepted.job_id)).status).toBe('queued');
    vi.spyOn(Date, 'now').mockReturnValue(now + 4001);
    const job = await api.job(accepted.job_id);
    expect(job).toMatchObject({ status: 'succeeded', result_type: 'backtest' });
    expect(await api.backtest(job.result_id!)).toEqual(mockBacktest(request));
    expect(await api.latestBacktest()).toEqual(mockBacktest(request));
  });
  it('runs 18 weeks with release, top-up and resale alerts and reconciled movements against the static plan', async () => {
    const plan = await api.fastPlan({ budget: 50_000_000 });
    const session = await api.createSimSession({
      plan_id: plan.plan_id,
      seed: 42,
      start_week: null,
    });
    const state = sessions.get(session.session_id)!;
    expect(await api.simAlerts(session.session_id)).toEqual([]);
    let previousSold = 0;
    for (let step = 1; step <= 17; step++) {
      const current = await api.advanceSimSession(session.session_id);
      expect(current.kpis.units_sold).toBeGreaterThanOrEqual(previousSold);
      previousSold = current.kpis.units_sold;
      if ([5, 8, 15].includes(step)) {
        const alert = (await api.simAlerts(session.session_id)).at(-1)!;
        expect(alert.recommended_action).toBe(
          step === 5 ? 'release' : step === 8 ? 'top_up' : 'resell',
        );
        if (step === 5) expect(alert.product_id).toContain('goa');
        if (step === 8) expect(alert.product_id).toContain('dubai');
        const pickup = await api.simPickup(
          session.session_id,
          alert.product_id,
          alert.travel_week,
        );
        const point = pickup.weeks.at(-1)!;
        if (step === 5)
          expect(point.bookings_on_hand).toBeLessThan(point.expected_p25);
        if (step === 8)
          expect(point.bookings_on_hand).toBeGreaterThan(point.expected_p75);
        const action = {
          alert_id: alert.alert_id,
          action: alert.recommended_action,
          parameters: null,
        };
        const result = await api.applySimAction(session.session_id, action);
        expect(result.applied).toBe(true);
        const ledger = await api.simLedger(session.session_id);
        expect(ledger.totals.profit_inr).toBe(result.kpis.realized_profit);
        if (step === 8) {
          expect(ledger.totals.topped_up_units).toBeGreaterThan(0);
          expect(result.kpis.realized_profit).toBeLessThan(
            current.kpis.realized_profit,
          );
        } else {
          expect(result.kpis.realized_profit).toBeGreaterThanOrEqual(
            current.kpis.realized_profit,
          );
        }
        await expect(
          api.applySimAction(session.session_id, action),
        ).rejects.toMatchObject({ status: 409 });
        expect((await api.simSession(session.session_id)).kpis).toEqual(
          result.kpis,
        );
      }
    }
    expect(state.session.status).toBe('finished');
    const final = await api.simSession(session.session_id);
    expect(final.current_week).toBe(final.end_week);
    const itemsSold = plan.lines.reduce(
      (sum, line) =>
        sum +
        mockPickup(state, line.product_id, line.travel_week)!.weeks.at(-1)!
          .bookings_on_hand,
      0,
    );
    expect(final.kpis.units_sold).toBe(itemsSold);
    expect(
      state.events
        .filter((event) => event.kind === 'booking')
        .reduce((sum, event) => sum + (event.units ?? 0), 0),
    ).toBe(itemsSold);
    const ledger = await api.simLedger(session.session_id);
    expect(final.kpis.sell_through_to_date).toBe(
      itemsSold /
        (ledger.totals.purchased_units + ledger.totals.topped_up_units),
    );
    expect(ledger.totals.profit_inr).toBeCloseTo(
      ledger.totals.revenue_inr - ledger.totals.cost_inr,
    );
    expect(ledger.totals.profit_inr).toBe(final.kpis.realized_profit);
    expect(ledger.totals.static_plan_profit).toBe(
      final.kpis.static_plan_profit,
    );
    for (const row of ledger.rows) {
      expect(row.purchased_units + row.topped_up_units).toBe(
        row.sold_units +
          row.released_units +
          row.resold_units +
          row.remaining_unsold_units +
          row.salvaged_units +
          row.expired_units,
      );
      expect(row.remaining_unsold_units).toBeGreaterThanOrEqual(0);
    }
    expect(
      (await api.simTimeline(session.session_id)).filter(
        (event) => event.kind === 'action',
      ),
    ).toHaveLength(3);
    await expect(
      api.advanceSimSession(session.session_id),
    ).rejects.toMatchObject({ status: 409 });
    const reset = await api.createSimSession({
      plan_id: plan.plan_id,
      seed: 42,
      start_week: null,
    });
    expect(reset).toEqual(final);
    expect(await api.simAlerts(reset.session_id)).toHaveLength(3);
    const lastGoa = plan.lines.findLast(
      (line) => line.destination_id === 'goa',
    )!;
    const points = mockPickup(
      state,
      lastGoa.product_id,
      lastGoa.travel_week,
    )!.weeks;
    expect(
      points.every(
        (point, index) =>
          index === 0 ||
          point.bookings_on_hand >= points[index - 1]!.bookings_on_hand,
      ),
    ).toBe(true);
  });
  it('dismisses with hold, leaves KPIs unchanged, and validates missing resources and invalid requests', async () => {
    const plan = await api.fastPlan({ budget: 50_000_000 });
    const session = await api.createSimSession({
      plan_id: plan.plan_id,
      seed: 42,
      start_week: null,
    });
    await api.advanceSimSession(session.session_id, 5);
    const alert = (await api.simAlerts(session.session_id))[0]!;
    const before = await api.simSession(session.session_id);
    const response = await api.applySimAction(session.session_id, {
      alert_id: alert.alert_id,
      action: 'hold',
      parameters: null,
    });
    expect(response.applied).toBe(true);
    expect(response.kpis).toEqual(before.kpis);
    expect((await api.simAlerts(session.session_id))[0]!.status).toBe(
      'dismissed',
    );
    expect(
      applyAction(sessions.get(session.session_id)!, {
        alert_id: 'missing',
        action: 'hold',
        parameters: null,
      }),
    ).toBeUndefined();
    await expect(api.simSession('missing')).rejects.toMatchObject({
      status: 404,
    });
    await expect(
      api.simPickup(session.session_id, 'missing', '2027-03-29'),
    ).rejects.toMatchObject({ status: 404 });
    await expect(
      api.createSimSession({
        plan_id: plan.plan_id,
        seed: 42,
        start_week: '2026-11-21',
      }),
    ).rejects.toMatchObject({ status: 422 });
    const invalid = await client.POST('/sim/sessions/{session_id}/advance', {
      params: { path: { session_id: session.session_id } },
      body: { weeks: 9, expected_version: null },
    });
    expect(invalid.response.status).toBe(422);
    await expect(
      api.createBacktest({ ...defaultBacktestRequest, budget: -1 }),
    ).rejects.toMatchObject({ status: 422 });
  });
});
