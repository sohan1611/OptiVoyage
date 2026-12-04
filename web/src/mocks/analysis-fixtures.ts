import { quoteDeadline } from '@/lib/order-deadline';
import type {
  PlanResponse,
  PricingCurve,
  RiskReport,
  RiskRequest,
  StressTest,
  TimingAnalysis,
} from '@/api/types';
import { meta, products } from './fixtures';
import { plans } from './optimizer-fixtures';

export const stressTests: StressTest[] = [
  {
    stress_id: 'demand-shock',
    label: 'Destination demand shock',
    description: 'Demand falls 25% across the largest destination exposures.',
    kind: 'destination_shock',
    parameters: { demand_change: -0.25 },
  },
  {
    stress_id: 'cancellations',
    label: 'Cancellation spike',
    description: 'Cancellation rates rise by 10 percentage points.',
    kind: 'cancellation_spike',
    parameters: { cancellation_change: 0.1 },
  },
  {
    stress_id: 'fx-move',
    label: 'Adverse FX move',
    description: 'International inventory costs rise 8%.',
    kind: 'fx_move',
    parameters: { cost_change: 0.08 },
  },
  {
    stress_id: 'price-war',
    label: 'Competitor price war',
    description: 'Market selling prices fall 12%.',
    kind: 'price_war',
    parameters: { price_change: -0.12 },
  },
  {
    stress_id: 'event-cancelled',
    label: 'Major event cancelled',
    description: 'Event-driven demand drops 30%.',
    kind: 'event_cancelled',
    parameters: { demand_change: -0.3 },
  },
];
const severity = (id: string) =>
  [0.22, 0.15, 0.12, 0.28, 0.2][
    stressTests.findIndex((test) => test.stress_id === id)
  ] ?? 0;

/** Produces deterministic INR scenario bins and reconciled contributions from the selected plan; positive VaR and CVaR denote losses. */
export function mockRisk(plan: PlanResponse, request: RiskRequest): RiskReport {
  const selected = request.stress_ids ?? [];
  const impact = Math.min(
    0.85,
    selected.reduce((sum, id) => sum + severity(id), 0),
  );
  const spend = plan.metrics.spend;
  const profit = plan.metrics.expected_profit * (1 - impact);
  const scale = spend * (1 + impact);
  const n = request.n_scenarios;
  const probLoss = spend ? 0.07 + impact * 0.18 : 0;
  const negative = [
    { lo: -scale * 0.18, hi: -scale * 0.12, count: Math.round(n * 0.01) },
    { lo: -scale * 0.12, hi: -scale * 0.075, count: Math.round(n * 0.04) },
    {
      lo: -scale * 0.075,
      hi: 0,
      count: Math.max(
        0,
        Math.round(n * probLoss) - Math.round(n * 0.01) - Math.round(n * 0.04),
      ),
    },
  ];
  const remaining = n - negative.reduce((sum, bin) => sum + bin.count, 0);
  const weights = Array.from({ length: 17 }, (_, i) => 9 - Math.abs(i - 8));
  const weightSum = weights.reduce((sum, weight) => sum + weight, 0);
  let assigned = 0;
  const counts = weights.map((weight, i) => {
    const count =
      i === 16
        ? remaining - assigned
        : Math.floor((remaining * weight) / weightSum);
    assigned += count;
    return count;
  });
  const negativeMean = negative.reduce(
    (sum, bin) => sum + (((bin.lo + bin.hi) / 2) * bin.count) / n,
    0,
  );
  const positiveMeanFactor = counts.reduce(
    (sum, count, i) => sum + (((i + 0.5) / 17) * count) / n,
    0,
  );
  const maxProfit = positiveMeanFactor
    ? (profit - negativeMean) / positiveMeanFactor
    : 0;
  const histogram = spend
    ? [
        ...negative,
        ...counts.map((count, i) => ({
          lo: (i / 17) * maxProfit,
          hi: ((i + 1) / 17) * maxProfit,
          count,
        })),
      ]
    : [];
  const cvar = scale * 0.108;
  const contributions = plan.lines.map((line) => ({
    line_id: line.line_id,
    destination_id: line.destination_id,
    cvar_contribution: spend ? (cvar * line.spend) / spend : 0,
    expected_profit: line.expected_profit * (1 - impact),
  }));
  const byDestination = new Map<string, RiskReport['by_destination'][number]>();
  const supplierSpend = new Map<string, number>();
  for (const line of plan.lines) {
    supplierSpend.set(
      line.supplier_id,
      (supplierSpend.get(line.supplier_id) ?? 0) + line.spend,
    );
    const destination = byDestination.get(line.destination_id) ?? {
      destination_id: line.destination_id,
      spend: 0,
      expected_profit: 0,
      cvar_contribution: 0,
    };
    destination.spend += line.spend;
    destination.expected_profit += line.expected_profit * (1 - impact);
    destination.cvar_contribution += spend ? (cvar * line.spend) / spend : 0;
    byDestination.set(line.destination_id, destination);
  }
  return {
    plan_id: plan.plan_id,
    n_scenarios: n,
    expected_profit: profit,
    std: Math.sqrt(
      histogram.reduce(
        (sum, bin) =>
          sum + (((bin.lo + bin.hi) / 2 - profit) ** 2 * bin.count) / n,
        0,
      ),
    ),
    var_95: scale * 0.075,
    cvar_95: cvar,
    prob_loss: probLoss,
    expected_sell_through:
      plan.metrics.expected_sell_through * (1 - impact * 0.25),
    expected_unsold_units:
      plan.metrics.expected_unsold_units +
      plan.metrics.expected_units_sold * impact * 0.25,
    expected_unsold_cost:
      plan.metrics.expected_unsold_cost + spend * impact * 0.25,
    expected_lost_sales_units:
      plan.metrics.expected_lost_sales_units * (1 - impact),
    histogram,
    contributions,
    by_destination: [...byDestination.values()],
    largest_destination_spend_share: spend
      ? Math.max(0, ...[...byDestination.values()].map((row) => row.spend)) /
        spend
      : 0,
    largest_supplier_spend_share: spend
      ? Math.max(0, ...supplierSpend.values()) / spend
      : 0,
    stress_results: selected.map((id) => ({
      stress_id: id,
      label: stressTests.find((test) => test.stress_id === id)!.label,
      expected_profit: plan.metrics.expected_profit * (1 - severity(id)),
      delta_profit: -plan.metrics.expected_profit * severity(id),
      cvar_95: spend * 0.108 * (1 + severity(id)),
      prob_loss: spend ? 0.07 + severity(id) * 0.18 : 0,
    })),
  };
}

function productLine(productId: string, week: string) {
  return [...plans.values()]
    .reverse()
    .flatMap((plan) => plan.lines)
    .find((line) => line.product_id === productId && line.travel_week === week);
}

/** Builds a price response in INR per unit using the same costs, quantities and selling price as a cached plan. */
export function mockPricing(productId: string, week: string): PricingCurve {
  const product = products.find((item) => item.product_id === productId)!;
  const line = productLine(productId, week);
  const cost = line?.unit_cost ?? product.base_rate;
  const current = line?.selling_price ?? Math.round(cost * 1.35);
  const quantity = line?.quantity ?? 100;
  const demand = line?.demand_p50 ?? 112;
  const market = Math.round(current * 1.06);
  const elasticity = -2.8;
  const price_floor = Math.round(market * 0.7);
  const price_cap = Math.round(market * 1.4);
  const support_band = {
    min: Math.round(current * 0.86),
    max: Math.round(current * 1.25),
  };
  const salvage = line?.salvage_value ?? cost * 0.65;
  const prices = [
    ...new Set([
      ...Array.from({ length: 25 }, (_, i) =>
        Math.round(cost * (0.8 + i * 0.06)),
      ),
      price_floor,
      price_cap,
      cost,
      current,
      market,
    ]),
  ].sort((a, b) => a - b);
  const points = prices.map((price) => {
    const expectedDemand = demand * (price / current) ** elasticity;
    const sold = Math.min(quantity, expectedDemand);
    const revenue = sold * price;
    return {
      price,
      conversion: Math.min(1, expectedDemand / (demand * 2)),
      expected_demand: expectedDemand,
      expected_revenue: revenue,
      expected_profit: revenue + (quantity - sold) * salvage - cost * quantity,
      in_support: price >= support_band.min && price <= support_band.max,
      within_guardrails: price >= price_floor && price <= price_cap,
    };
  });
  const eligible = points.filter((point) => point.within_guardrails);
  const optimal = eligible.reduce(
    (best, point) =>
      point.expected_profit > best.expected_profit ? point : best,
    eligible[0]!,
  );
  const expectedSales = Math.min(quantity, optimal.expected_demand);
  return {
    product_id: productId,
    travel_week: week,
    unit_cost: cost,
    market_rate: market,
    current_price: current,
    optimal_price: optimal.price,
    break_even_price:
      expectedSales > 0
        ? (quantity * cost - (quantity - expectedSales) * salvage) /
          expectedSales
        : null,
    break_even_reason:
      expectedSales > 0 ? null : 'No expected sales at the recommended price.',
    price_floor,
    price_cap,
    support_band,
    support_reason: null,
    elasticity,
    points,
    markdown_ladder: [
      {
        days_before: 28,
        price: optimal.price,
        trigger: 'Open at the modeled price with the highest expected profit.',
      },
      {
        days_before: 14,
        price: Math.max(price_floor, Math.round(optimal.price * 0.95)),
        trigger: 'Apply if sell-through is below 65%.',
      },
      {
        days_before: 7,
        price: Math.max(price_floor, Math.round(optimal.price * 0.88)),
        trigger: 'Apply if sell-through is below 80%.',
      },
      {
        days_before: 2,
        price: Math.max(price_floor, cost, Math.round(optimal.price * 0.8)),
        trigger: 'Clear remaining inventory above unit cost.',
      },
    ],
  };
}

/** Projects weekly INR acquisition costs and remaining availability from the fixed dataset date. */
export function mockTiming(productId: string, week: string): TimingAnalysis {
  const pricing = mockPricing(productId, week);
  const index = products.findIndex(
    (product) => product.product_id === productId,
  );
  const weeks = Math.max(
    0,
    Math.min(
      6,
      Math.floor(
        (Date.parse(week) - Date.parse(meta.dataset.as_of)) / 604800000,
      ),
    ),
  );
  const untilExpiry = index === 5 ? -1 : 2;
  const wait = untilExpiry < 0 || (index % 2 === 1 && weeks >= 2);
  const recommended = wait && untilExpiry >= 0 ? 1 : 0;
  const points = Array.from({ length: weeks + 1 }, (_, i) => ({
    weeks_from_now: i,
    expected_unit_cost: Math.round(
      pricing.unit_cost *
        (wait
          ? 1 - 0.04 * Math.min(i, 1) + 0.025 * Math.max(0, i - 1)
          : 1 + i * 0.035),
    ),
    availability_probability: Math.max(0.3, 0.98 - i * (wait ? 0.065 : 0.11)),
    expected_value: 0,
  })).map((point) => ({
    ...point,
    expected_value:
      (pricing.optimal_price - point.expected_unit_cost) *
      point.availability_probability,
  }));
  const chosen = points[recommended]!;
  const buyBy = new Date('2026-11-16T00:00:00Z');
  const expiry = new Date(buyBy);
  expiry.setUTCDate(expiry.getUTCDate() + untilExpiry * 7);
  buyBy.setUTCDate(buyBy.getUTCDate() + recommended * 7);
  return {
    product_id: productId,
    travel_week: week,
    recommendation: wait ? 'wait' : 'buy_now',
    buy_by: buyBy.toISOString().slice(0, 10),
    expected_rate_change: chosen.expected_unit_cost - pricing.unit_cost,
    availability_probability: chosen.availability_probability,
    offer_expires: expiry.toISOString().slice(0, 10),
    ...quoteDeadline(expiry.toISOString().slice(0, 10), meta.dataset.as_of),
    weeks_until_expiry: untilExpiry,
    expected_cost_of_waiting:
      (chosen.expected_unit_cost - pricing.unit_cost) *
      chosen.availability_probability,
    quote_age_weeks: index % 3,
    stale_quote: index % 3 > 1,
    offer_expiry_reason:
      untilExpiry < 0
        ? 'The latest offer expired before the decision week.'
        : null,
    quote_age_reason: null,
    rationale:
      untilExpiry < 0
        ? 'Wait for a refreshed quote before committing inventory.'
        : wait
          ? 'A short supplier promotion is expected next week. Availability remains sufficient; secure inventory before rates recover.'
          : 'Rates are expected to rise while remaining availability falls. Lock the current unit cost to protect contribution margin.',
    points,
  };
}
