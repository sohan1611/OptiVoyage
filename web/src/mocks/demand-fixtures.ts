import { quoteDeadline } from '@/lib/order-deadline';
import type {
  DemandHeatmap,
  ItemForecast,
  ModelMetrics,
  OpportunityPage,
  Product,
} from '@/api/types';
import { destinations, meta, mockOffers, products } from './fixtures';

function weekAt(offset: number): string {
  const date = new Date(`${meta.dataset.horizon_start}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + offset * 7);
  return date.toISOString().slice(0, 10);
}
export const weeks = Array.from({ length: 18 }, (_, i) => weekAt(i));
const model: ItemForecast['model'] = {
  name: 'lightgbm_quantile_cqr',
  version: '1.2.0',
  trained_at: '2026-11-19T06:00:00Z',
  training_data_end: '2026-11-09',
  forecast_origin: '2026-11-16',
  dataset_revision: meta.dataset.config_hash,
};
function eventsFor(id: string): ItemForecast['events'] {
  return [
    {
      name: 'Christmas',
      kind: 'holiday',
      source: 'Simulated calendar',
      start_date: '2026-12-25',
      end_date: '2026-12-25',
      intensity: 0.9,
    },
    {
      name: 'New Year',
      kind: 'holiday',
      source: 'Simulated calendar',
      start_date: '2026-12-31',
      end_date: '2027-01-01',
      intensity: 0.98,
    },
    ...(id === 'goa'
      ? [
          {
            name: 'Sunburn Festival',
            kind: 'festival',
            source: 'Simulated destination events',
            start_date: '2026-12-28',
            end_date: '2026-12-30',
            intensity: 1,
          },
        ]
      : []),
    ...(id === 'dubai'
      ? [
          {
            name: 'Dubai Shopping Festival',
            kind: 'festival',
            source: 'Simulated destination events',
            start_date: '2026-12-07',
            end_date: '2027-01-10',
            intensity: 0.8,
          },
        ]
      : []),
  ];
}
function demand(product: Product, offset: number): number {
  const index = products.indexOf(product);
  const base = (product.kind === 'hotel_room' ? 620 : 380) + index * 13;
  const week = weekAt(offset);
  const monthDay = week.slice(5);
  if (product.destination_id === 'maldives') return base;
  const peak = monthDay >= '12-21' && monthDay <= '12-31';
  const holiday =
    peak && ['goa', 'dubai'].includes(product.destination_id) ? 1.85 : 1;
  const dip =
    product.destination_id === 'manali' &&
    monthDay >= '01-18' &&
    monthDay <= '02-08'
      ? 0.6
      : 1;
  return Math.round(
    base * holiday * dip * (1 + 0.12 * Math.sin(offset * 0.45 + index)),
  );
}
export function mockItemForecast(
  productId: string,
  driverWeek?: string,
): ItemForecast | undefined {
  const product = products.find((p) => p.product_id === productId);
  if (!product) return undefined;
  const forecast = weeks.map((stay_week, i) => {
    const q50 = demand(product, i);
    return {
      stay_week,
      q05: Math.round(q50 * 0.55),
      q10: Math.round(q50 * 0.65),
      q25: Math.round(q50 * 0.82),
      q50,
      q75: Math.round(q50 * 1.2),
      q90: Math.round(q50 * 1.4),
      q95: Math.round(q50 * 1.55),
    };
  });
  const selected =
    forecast.find((point) => point.stay_week === driverWeek) ?? forecast[0]!;
  const events = eventsFor(product.destination_id);
  const selectedDate = new Date(`${selected.stay_week}T00:00:00Z`);
  selectedDate.setUTCDate(selectedDate.getUTCDate() + 6);
  const event = events.find(
    (e) =>
      e.start_date <= selectedDate.toISOString().slice(0, 10) &&
      e.end_date >= selected.stay_week,
  );
  const history = Array.from({ length: 100 }, (_, i) => {
    // Stop before the decision date; the gap is deliberately not observed.
    const offset = i - 102;
    const unconstrained = demand(product, offset);
    const peak =
      weekAt(offset).slice(5) >= '12-16' && weekAt(offset).slice(5) <= '12-31';
    const sold_out = peak || i % 9 === 0;
    return {
      stay_week: weekAt(offset),
      unconstrained,
      bookings: sold_out ? Math.round(unconstrained * 0.74) : unconstrained,
      sold_out,
    };
  });
  const as_of = meta.dataset.as_of;
  const decisionMonday = Date.parse('2026-11-16');
  const onBooks = (week: string, q50: number) =>
    Math.round(
      q50 *
        Math.max(
          0,
          0.48 - ((Date.parse(week) - decisionMonday) / 604_800_000) * 0.04,
        ),
    );
  const cutoffLead = Math.round(
    (Date.parse(selected.stay_week) - decisionMonday) / 604_800_000,
  );
  const driverAvailable = selected !== forecast.at(-1);
  return {
    product,
    history,
    forecast,
    events,
    as_of,
    series: [
      ...history.map((week) => ({
        stay_week: week.stay_week,
        observed_net_bookings: week.bookings,
        reconstructed_demand: week.unconstrained,
        censoring_corrected: week.sold_out,
        reconstruction_reason: week.sold_out
          ? 'Completed stay sold out before travel.'
          : null,
        on_books: week.bookings,
        remaining_demand: {
          q05: 0,
          q10: 0,
          q25: 0,
          q50: 0,
          q75: 0,
          q90: 0,
          q95: 0,
        },
      })),
      ...forecast.map(({ stay_week, q05, q10, q25, q50, q75, q90, q95 }) => {
        const booked = onBooks(stay_week, q50);
        return {
          stay_week,
          observed_net_bookings: booked,
          reconstructed_demand: null,
          censoring_corrected: null,
          reconstruction_reason:
            'Training targets are available for completed stay weeks only.',
          on_books: booked,
          remaining_demand: {
            q05: q05 - booked,
            q10: q10 - booked,
            q25: q25 - booked,
            q50: q50 - booked,
            q75: q75 - booked,
            q90: q90 - booked,
            q95: q95 - booked,
          },
        };
      }),
    ],
    pickup_curve: {
      cancellation_rate: 0.092,
      cancellation_rate_reason: null,
      points: Array.from(
        { length: Math.max(12 - cutoffLead, 0) + 1 },
        (_, index) => {
          const lead = Math.max(12, cutoffLead) - index;
          const comparable = lead <= 10;
          const observed = onBooks(selected.stay_week, selected.q50);
          return {
            weeks_before_travel: lead,
            observed_net_bookings: Math.max(
              0,
              observed - (lead - cutoffLead) * 18,
            ),
            historical_average: comparable
              ? Math.round(selected.q50 * (12 - lead) * 0.04)
              : null,
            historical_sample_count: comparable ? 24 + index : 0,
            historical_reason: comparable
              ? null
              : 'No completed same-product stays cover this lead.',
          };
        },
      ),
    },
    driver_availability: {
      available: driverAvailable,
      reason: driverAvailable
        ? null
        : 'No local explanation is available for this forecast week.',
    },
    driver_week: selected.stay_week,
    drivers: driverAvailable
      ? [
          {
            feature: 'seasonality',
            label: 'Seasonal demand',
            contribution: Math.round(selected.q50 * 0.22),
          },
          {
            feature: 'calendar',
            label: event?.name ?? 'Calendar effects',
            contribution: Math.round(selected.q50 * (event ? 0.28 : -0.04)),
          },
          {
            feature: 'recent_demand',
            label: 'Recent booking trend',
            contribution: Math.round(selected.q50 * 0.12),
          },
          {
            feature: 'price',
            label: 'Relative selling price',
            contribution: -Math.round(selected.q50 * 0.09),
          },
          {
            feature: 'lead',
            label: 'Booking lead time',
            contribution: Math.round(selected.q50 * -0.03),
          },
        ]
      : [],
    model,
  };
}
export const itemForecasts = products.map((p) =>
  mockItemForecast(p.product_id)!,
);
export const heatmap: DemandHeatmap = {
  weeks,
  destinations,
  cells: destinations.flatMap((destination, di) =>
    weeks.map((week, wi) => {
      const forecasts = itemForecasts.filter(
        (f) => f.product.destination_id === destination.destination_id,
      );
      const sum = (key: 'q10' | 'q50' | 'q90') =>
        forecasts.reduce((total, f) => total + f.forecast[wi]![key], 0);
      const end = weekAt(wi + 1);
      const events = eventsFor(destination.destination_id).filter(
        (e) => e.start_date < end && e.end_date >= week,
      );
      const event =
        events.sort((a, b) => b.intensity - a.intensity)[0]?.name ?? null;
      return {
        destination_id: destination.destination_id,
        week,
        p10: sum('q10'),
        p50: sum('q50'),
        p90: sum('q90'),
        yoy_lift:
          destination.destination_id === 'maldives'
            ? 0.04
            : Math.max(
                -0.15,
                Math.min(
                  0.45,
                  -0.08 +
                    di * 0.025 +
                    Math.sin(wi * 0.5) * 0.19 +
                    (event ? 0.18 : 0),
                ),
              ),
        event,
      };
    }),
  ),
};
const rankedOffers = [
  ...mockOffers.filter((_, index) => index % 2 === 0),
  ...mockOffers.filter((_, index) => index % 2 !== 0),
];
export const opportunities: OpportunityPage['items'] = Array.from(
  { length: 60 },
  (_, i) => {
    const offer = rankedOffers[i];
    const productIndex = i % products.length;
    const product = products[productIndex]!;
    const destination = destinations.find(
      (d) => d.destination_id === product.destination_id,
    )!;
    const forecast = itemForecasts[productIndex]!.forecast;
    const point = offer
      ? forecast.find((entry) => entry.stay_week === offer.travel_week)!
      : forecast.find(
          (entry) =>
            !mockOffers.some(
              (candidate) =>
                candidate.product === product &&
                candidate.travel_week === entry.stay_week,
            ),
        )!;
    const market_rate = Math.round(product.base_rate * 1.3);
    const unit_margin = market_rate - product.base_rate;
    const sell_through_probability = 0.93 - i * 0.003;
    const demand_gap = offer
      ? (0.98 - i * 0.009) / (unit_margin * sell_through_probability)
      : 0;
    return {
      item_id: `${product.product_id}-${point.stay_week}`,
      product_id: product.product_id,
      product_name: product.name,
      kind: product.kind,
      destination_id: destination.destination_id,
      destination_name: destination.name,
      travel_week: point.stay_week,
      score: demand_gap * unit_margin * sell_through_probability,
      demand_p50: point.q50,
      demand_p10: point.q10,
      demand_p90: point.q90,
      demand_gap,
      score_components: { demand_gap, unit_margin, sell_through_probability },
      offer_id: offer?.offer_id ?? null,
      supplier_id: offer ? product.supplier_id : null,
      supplier_name: offer ? product.supplier_name : null,
      available_units: offer?.available_units ?? 0,
      buy_by: offer?.buy_by ?? null,
      ...(offer
        ? quoteDeadline(offer.buy_by, meta.dataset.as_of)
        : { order_deadline: null, deadline_status: null }),
      lead_weeks: offer
        ? Math.round(
            (Date.parse(offer.travel_week) - Date.parse('2026-11-23')) /
              604800000,
          )
        : null,
      unit_cost: product.base_rate,
      market_rate,
      rate_discount: 1 - product.base_rate / market_rate,
      margin: unit_margin,
      sell_through_probability,
      reasons: [
        { code: 'DEMAND_SURGE', label: 'Demand above the seasonal baseline' },
      ],
    };
  },
);
const overallModelMetrics = {
  model,
  wape: 0.19,
  pinball: 0.065,
  coverage_p10_p90: 0.81,
  bias: 0.015,
  baseline_wape_seasonal_naive: 0.27,
  baseline_wape_moving_average: 0.31,
  calibration: [0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95].map((nominal, i) => ({
    nominal,
    empirical: nominal + [-0.01, -0.005, 0.01, 0.005, 0.015, 0.005, 0.005][i]!,
  })),
  unconstraining_recovery: 0.97,
  unconstraining_wape: 0.08,
  raw_bookings_wape: 0.21,
};

export const modelMetrics: ModelMetrics = {
  ...overallModelMetrics,
  by_lead: [4, 8, 12].map((lead, i) => ({
    segment: `lead ${lead}`,
    wape: 0.17 + i * 0.02,
    coverage_p10_p90: 0.81,
    rows: 480,
    baseline_wape_seasonal_naive: [0.24, 0.27, 0.3][i]!,
    bias: [-0.01, 0.015, 0.04][i]!,
    low_support: false,
  })),
  by_dest_type: ['beach', 'heritage', 'mountain', 'city', 'island'].map(
    (segment, i) => ({
      segment,
      wape: 0.17 + i * 0.01,
      coverage_p10_p90: 0.81,
      rows: segment === 'island' ? 160 : 320,
      baseline_wape_seasonal_naive: [0.25, 0.29, 0.26, 0.19, 0.3][i]!,
      bias: [0.02, 0.03, -0.01, 0.01, 0.035][i]!,
      low_support: segment === 'island',
    }),
  ),
  remaining_demand: {
    wape: 0.3204,
    bias: 0.0148,
    coverage_p10_p90: 0.9282,
    rows: 15_840,
    calibration: [0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95].map((nominal, i) => ({
      nominal,
      empirical: [0.018, 0.043, 0.169, 0.493, 0.868, 0.9712, 0.989][i]!,
    })),
    by_lead: [4, 8, 12].map((lead, i) => ({
      segment: `lead ${lead}`,
      wape: [0.5837, 0.3423, 0.2792][i]!,
      bias: [0.031, -0.012, 0.019][i]!,
      coverage_p10_p90: [0.9089, 0.9331, 0.9426][i]!,
      rows: 5_280,
      low_support: false,
    })),
    method: 'rolling_origin_pickup+direct_net_arrivals',
  },
};

const legacySegments = (segments: ModelMetrics['by_lead']) =>
  segments.map(({ segment, wape, coverage_p10_p90, rows }) => ({
    segment,
    wape,
    coverage_p10_p90,
    rows,
  }));

export const legacyModelMetrics = {
  ...overallModelMetrics,
  by_lead: legacySegments(modelMetrics.by_lead),
  by_dest_type: legacySegments(modelMetrics.by_dest_type),
};
