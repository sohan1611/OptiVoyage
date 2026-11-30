import type {
  BacktestReport,
  BacktestRequest,
  SimActionInput,
  SimActionRequest,
  SimActionResult,
  SimAlert,
  SimEvent,
  SimSession,
  PlanResponse,
  PlanLine,
  PickupSeries,
} from '@/api/types';
import { meta } from './fixtures';

export const strategies: BacktestRequest['strategies'] = [
  'naive_last_year',
  'proportional',
  'newsvendor_greedy',
  'optivoyage',
  'oracle',
];
export const seasons: BacktestRequest['seasons'] = [
  'diwali_2024',
  'christmas_2024',
  'summer_2025',
  'diwali_2025',
  'christmas_2025',
  'summer_2026',
];
export function mockBacktest(request: BacktestRequest): BacktestReport {
  const ratios = {
    naive_last_year: 0.45,
    proportional: 0.58,
    newsvendor_greedy: 0.7,
    optivoyage: 0.8,
    oracle: 1,
  };
  const results = request.seasons.flatMap((season) =>
    request.strategies.map((strategy) => {
      const index = seasons.indexOf(season);
      const ratio = ratios[strategy];
      const spend = request.budget;
      const realized_profit = Math.round(
        spend * (0.25 + index * 0.035) * ratio,
      );
      const sell_through = 0.64 + ratio * 0.32;
      const unsold_units = Math.round((spend / 5000) * (1 - sell_through));
      return {
        strategy,
        season,
        spend,
        realized_profit,
        realized_roi: spend > 0 ? realized_profit / spend : null,
        sell_through,
        unsold_units,
        unsold_cost: unsold_units * 5000,
        lost_sales_units: Math.round((spend / 5000) * (1 - ratio) * 0.3),
        cvar_95:
          spend *
          (strategy === 'oracle'
            ? 0.003
            : strategy === 'optivoyage'
              ? 0.01
              : 0.08 * (1 - ratio)),
      };
    }),
  );
  const oracle = results
    .filter((row) => row.strategy === 'oracle')
    .reduce((sum, row) => sum + row.realized_profit, 0);
  return {
    request,
    results,
    summary: request.strategies.map((strategy) => {
      const rows = results.filter((row) => row.strategy === strategy);
      const total_realized_profit = rows.reduce(
        (sum, row) => sum + row.realized_profit,
        0,
      );
      return {
        strategy,
        total_realized_profit,
        mean_roi: (() => {
          const defined = rows.flatMap((row) =>
            row.realized_roi === null ? [] : [row.realized_roi],
          );
          return defined.length
            ? defined.reduce((sum, value) => sum + value, 0) / defined.length
            : null;
        })(),
        mean_sell_through:
          rows.reduce((sum, row) => sum + row.sell_through, 0) / rows.length,
        worst_season_profit: Math.min(
          ...rows.map((row) => row.realized_profit),
        ),
        share_of_oracle: oracle ? total_realized_profit / oracle : 0,
      };
    }),
    generated_at: '2026-11-20T09:00:00Z',
    simulated: true,
  };
}
export const defaultBacktestRequest: BacktestRequest = {
  budget: 50_000_000,
  seed: 42,
  strategies,
  seasons,
  risk_aversion: 0.5,
  decision_lead_weeks: 12,
};
export const reports = new Map<string, BacktestReport>();
export let latestReport: BacktestReport | null = mockBacktest(
  defaultBacktestRequest,
);
export function storeReport(id: string, request: BacktestRequest) {
  latestReport = mockBacktest(request);
  reports.set(id, latestReport);
}
export const addWeeks = (date: string, count: number) =>
  new Date(Date.parse(date + 'T00:00:00Z') + count * 604800000)
    .toISOString()
    .slice(0, 10);
type Simulation = {
  session: SimSession;
  plan: PlanResponse;
  step: number;
  seed: number;
  alerts: SimAlert[];
  events: SimEvent[];
  impact: number;
  recovered: number;
  /** Responses keyed by Idempotency-Key so a retried write is not applied twice. */
  receipts: Map<string, unknown>;
};
export const sessions = new Map<string, Simulation>();
let sequence = 0;
function pickupPoint(
  line: PlanLine,
  start: string,
  step: number,
): PickupSeries['weeks'][number] {
  const travelLead = Math.max(
    0,
    Math.round((Date.parse(line.travel_week) - Date.parse(start)) / 604800000),
  );
  const index = Math.min(step, travelLead);
  const expected =
    (Math.floor(line.quantity) * 0.85 * (index + 1)) / (travelLead + 1);
  const ratio =
    index >= 4 && line.destination_id === 'goa'
      ? (4 + 0.2 * (index - 3)) / (index + 1)
      : index >= 8 && line.destination_id === 'dubai'
        ? Math.min(1.65, 1 + 0.3 * (index - 7))
        : 1;
  return {
    lead: travelLead - index,
    bookings_on_hand: Math.min(
      Math.floor(line.quantity),
      Math.floor(expected * ratio),
    ),
    expected_p25: expected * 0.8,
    expected_p50: expected,
    expected_p75: expected * 1.2,
    reforecast_demand: expected * ratio * 1.08,
  };
}
function updateKpis(state: Simulation) {
  const quantity = state.plan.lines.reduce(
    (sum, line) => sum + Math.floor(line.quantity),
    0,
  );
  const observations = state.plan.lines.map((line) => ({
    line,
    point: pickupPoint(line, state.session.start_week, state.step),
  }));
  const sold = observations.reduce(
    (sum, item) => sum + item.point.bookings_on_hand,
    0,
  );
  const revenue = observations.reduce(
    (sum, item) => sum + item.point.bookings_on_hand * item.line.selling_price,
    0,
  );
  const cost = observations.reduce(
    (sum, item) => sum + item.point.bookings_on_hand * item.line.unit_cost,
    0,
  );
  const finalSold = state.plan.lines.reduce(
    (sum, line) =>
      sum + pickupPoint(line, state.session.start_week, 17).bookings_on_hand,
    0,
  );
  state.session.kpis = {
    realized_profit: revenue - cost + state.impact,
    static_plan_profit: revenue - cost,
    realized_revenue: revenue + state.impact,
    units_sold: sold,
    sell_through_to_date: quantity ? sold / quantity : 0,
    units_unsold_projected: Math.max(0, quantity - finalSold - state.recovered),
  };
}
export function createSimulation(
  plan: PlanResponse,
  start = meta.dataset.horizon_start,
  seed = 42,
): SimSession {
  const existing = [...sessions.values()].find(
    (state) =>
      state.plan.plan_id === plan.plan_id &&
      state.seed === seed &&
      state.session.start_week === start,
  );
  if (existing) return existing.session;
  const session: SimSession = {
    session_id: 'sim-' + String(++sequence),
    plan_id: plan.plan_id,
    start_week: start,
    current_week: start,
    end_week: addWeeks(start, 17),
    status: 'running',
    version: 0,
    items: plan.lines.length,
    kpis: {
      realized_revenue: 0,
      realized_profit: 0,
      static_plan_profit: 0,
      units_sold: 0,
      units_unsold_projected: 0,
      sell_through_to_date: 0,
    },
  };
  const state: Simulation = {
    session,
    plan,
    step: 0,
    seed,
    alerts: [],
    events: [],
    impact: 0,
    recovered: 0,
    receipts: new Map(),
  };
  updateKpis(state);
  state.events.push({
    week: start,
    kind: 'booking',
    product_id: null,
    units: session.kpis.units_sold,
    amount: session.kpis.realized_revenue,
    message: 'Opening bookings on hand settled.',
  });
  sessions.set(session.session_id, state);
  return session;
}
export function advanceSimulation(state: Simulation, weeks: number) {
  const last = Math.min(17, state.step + weeks);
  while (state.step < last) {
    const previous = state.session.kpis;
    state.step++;
    state.session.version++;
    const week = addWeeks(state.session.start_week, state.step);
    state.session.current_week = week;
    updateKpis(state);
    state.events.push({
      week,
      kind: 'booking',
      product_id: null,
      units: state.session.kpis.units_sold - previous.units_sold,
      amount: state.session.kpis.realized_revenue - previous.realized_revenue,
      message: 'Weekly bookings settled.',
    });
    const scenario =
      state.step === 5
        ? ([
            'goa',
            'pickup_lag',
            'warning',
            'release',
            'Goa pickup is below P25. Release inventory before the deadline.',
            0.012,
          ] as const)
        : state.step === 8
          ? ([
              'dubai',
              'pickup_surge',
              'info',
              'top_up',
              'Dubai pickup exceeds P75. Top up inventory to capture demand.',
              0.018,
            ] as const)
          : state.step === 15
            ? ([
                '',
                'unsold_stock',
                'critical',
                'resell',
                'Unsold stock is nearing travel. Resell remaining inventory.',
                0.008,
              ] as const)
            : null;
    if (scenario) {
      const line = scenario[0]
        ? state.plan.lines.findLast(
            (item) => item.destination_id === scenario[0],
          )
        : state.plan.lines.at(-1);
      if (line) {
        const exposure = Math.max(
          0,
          line.spend - line.expected_sales * line.unit_cost,
        );
        const weeks = Math.max(
          0,
          Math.round(
            (Date.parse(line.travel_week) - Date.parse(week)) / 604800000,
          ),
        );
        const alert: SimAlert = {
          alert_id: state.session.session_id + '-' + String(state.step),
          week,
          kind: scenario[1],
          product_id: line.product_id,
          product_name: line.product_name,
          travel_week: line.travel_week,
          severity: scenario[2],
          recommended_action: scenario[3],
          message: scenario[4],
          expected_impact: Math.round(state.plan.metrics.spend * scenario[5]),
          status: 'open',
          exposure,
          weeks_to_travel: weeks,
          priority: exposure / (1 + weeks),
          repeats: 0,
        };
        state.alerts.push(alert);
        state.events.push({
          week,
          kind: 'alert',
          product_id: line.product_id,
          units: null,
          amount: null,
          message: alert.message,
        });
      }
    }
  }
  state.session.status = state.step === 17 ? 'finished' : 'running';
  updateKpis(state);
  return state.session;
}
/** Projected changes for an action, mirroring the server's preview fields. */
function actionDeltas(
  state: Simulation,
  alert: SimAlert,
  action: SimActionRequest['action'],
) {
  if (action === 'hold')
    return {
      cash: 0,
      spend: 0,
      exposure: 0,
      inventory: 0,
      projected_profit: 0,
    };
  const units = Math.ceil(
    state.plan.lines.reduce((sum, line) => sum + line.quantity, 0) * 0.02,
  );
  const unitCost =
    state.plan.metrics.spend / Math.max(1, state.plan.metrics.units_bought);
  const spend = action === 'top_up' ? Math.round(units * unitCost) : 0;
  const inventory = action === 'top_up' ? units : -units;
  return {
    cash: alert.expected_impact - spend,
    spend,
    exposure: Math.round(inventory * unitCost),
    inventory,
    projected_profit: alert.expected_impact,
  };
}
export function applyAction(
  state: Simulation,
  body: SimActionInput,
): SimActionResult | undefined {
  const alert = state.alerts.find((item) => item.alert_id === body.alert_id);
  if (
    !alert ||
    alert.status !== 'open' ||
    alert.week !== state.session.current_week
  )
    return;
  const budget_policy =
    body.action === 'top_up' && body.allow_budget_overrun
      ? 'allow_overrun'
      : 'plan_budget';
  const deltas = actionDeltas(state, alert, body.action);
  if (body.dry_run)
    return {
      alert_id: alert.alert_id,
      action: body.action,
      applied: false,
      dry_run: true,
      version: state.session.version,
      budget_policy,
      deltas,
      expected_impact: body.action === 'hold' ? 0 : alert.expected_impact,
      message: `Preview of ${body.action.replace('_', ' ')}; nothing was applied.`,
      kpis: state.session.kpis,
    };
  const applied = alert.status === 'open' && body.action !== 'hold';
  if (alert.status === 'open') {
    state.session.version++;
    alert.status = applied ? 'accepted' : 'dismissed';
    if (applied) {
      state.impact += alert.expected_impact;
      state.recovered += Math.ceil(
        state.plan.lines.reduce((sum, line) => sum + line.quantity, 0) * 0.02,
      );
    }
    state.events.push({
      week: state.session.current_week,
      kind: 'action',
      product_id: alert.product_id,
      units: null,
      amount: applied ? alert.expected_impact : 0,
      message: applied
        ? `${body.action.replace('_', ' ')} accepted.`
        : 'Recommendation dismissed; hold inventory.',
    });
    updateKpis(state);
  }
  return {
    alert_id: alert.alert_id,
    action: body.action,
    applied: true,
    dry_run: false,
    version: state.session.version,
    budget_policy,
    deltas,
    expected_impact: applied ? alert.expected_impact : 0,
    message: applied ? 'Action applied to inventory.' : 'Inventory held.',
    kpis: state.session.kpis,
  };
}
export function mockPickup(
  state: Simulation,
  product: string,
  travelWeek: string,
): PickupSeries | undefined {
  const line = state.plan.lines.find(
    (item) => item.product_id === product && item.travel_week === travelWeek,
  );
  if (!line) return;
  const travelLead = Math.max(
    0,
    Math.round(
      (Date.parse(travelWeek) - Date.parse(state.session.start_week)) /
        604800000,
    ),
  );
  return {
    weeks: Array.from(
      { length: Math.min(state.step, travelLead) + 1 },
      (_, index) => pickupPoint(line, state.session.start_week, index),
    ),
  };
}
export function resetOperationsMocks() {
  sessions.clear();
  reports.clear();
  sequence = 0;
  latestReport = mockBacktest(defaultBacktestRequest);
}
