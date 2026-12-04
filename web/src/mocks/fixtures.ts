import { quoteDeadline } from '@/lib/order-deadline';
import type { components } from '@/api/schema';
import type {
  CapabilityKey,
  Destination,
  MetaResponse,
  PlanInput,
  PlanLine,
  PlanRequest,
  PlanResponse,
  Product,
} from '@/api/types';

const places: [
  string,
  string,
  string,
  string,
  string,
  string,
  number,
  number,
][] = [
  ['goa', 'Goa', 'India', 'West India', 'beach', 'GOI', 15.2993, 74.124],
  [
    'jaipur',
    'Jaipur',
    'India',
    'North India',
    'heritage',
    'JAI',
    26.9124,
    75.7873,
  ],
  [
    'udaipur',
    'Udaipur',
    'India',
    'North India',
    'heritage',
    'UDR',
    24.5854,
    73.7125,
  ],
  [
    'manali',
    'Manali',
    'India',
    'North India',
    'mountain',
    'KUU',
    32.2432,
    77.1892,
  ],
  ['kochi', 'Kochi', 'India', 'South India', 'coastal', 'COK', 9.9312, 76.2673],
  [
    'port_blair',
    'Port Blair',
    'India',
    'Islands',
    'island',
    'IXZ',
    11.6234,
    92.7265,
  ],
  ['mumbai', 'Mumbai', 'India', 'West India', 'city', 'BOM', 19.076, 72.8777],
  ['dubai', 'Dubai', 'UAE', 'Middle East', 'city', 'DXB', 25.2048, 55.2708],
  [
    'singapore',
    'Singapore',
    'Singapore',
    'Southeast Asia',
    'city',
    'SIN',
    1.3521,
    103.8198,
  ],
  [
    'bangkok',
    'Bangkok',
    'Thailand',
    'Southeast Asia',
    'city',
    'BKK',
    13.7563,
    100.5018,
  ],
  [
    'bali',
    'Bali',
    'Indonesia',
    'Southeast Asia',
    'island',
    'DPS',
    -8.4095,
    115.1889,
  ],
  [
    'maldives',
    'Maldives',
    'Maldives',
    'Indian Ocean',
    'island',
    'MLE',
    4.1755,
    73.5093,
  ],
];
export const destinations: Destination[] = places.map(
  ([destination_id, name, country, region, dest_type, airport, lat, lon]) => ({
    destination_id,
    name,
    country,
    region,
    dest_type,
    airport,
    lat,
    lon,
    is_international: country !== 'India',
    product_count: 2,
    open_offer_count: 4,
  }),
);
const capabilityKeys: CapabilityKey[] = [
  'assistant',
  'custom_frontier',
  'fresh_backtest',
  'stress_tests',
  'oversized_risk',
  'unbaked_explanations',
  'unbaked_explanation_weeks',
  'concurrent_compute',
  'import_publish',
];
export const meta: MetaResponse = {
  dataset: {
    preset: 'small',
    config_hash: '948a1b8aa872',
    seed: 42,
    as_of: '2026-11-20',
    history_start: '2023-11-20',
    horizon_start: '2026-11-30',
    horizon_end: '2027-03-29',
    generated_at: '2026-11-20T06:00:00Z',
    simulated: true,
    source: 'Synthetic market twin',
  },
  counts: {
    destinations: 12,
    suppliers: 24,
    hotel_products: 12,
    flight_products: 12,
    open_offers: 48,
  },
  currency: 'INR',
  engine_version: '0.1.0',
  default_budget: 50_000_000,
  capabilities: {
    ...Object.fromEntries(
      capabilityKeys.map((key) => [
        key,
        { available: true, reason: null, alternative: null },
      ]),
    ),
    accounts: {
      available: false,
      signup_available: false,
      google_available: false,
      google_client_id: null,
      reason: 'Account sign-in is disabled.',
      alternative: null,
    },
  },
  build: {
    api_version: '1.0.0',
    engine_version: '0.1.0',
    git_sha: null,
    built_at: null,
    profile: 'normal',
    compute_mode: 'live',
  },
};

/** Free-host metadata: restricted computations report a reason and an alternative. */
export const freeMeta: MetaResponse = {
  ...meta,
  capabilities: {
    accounts: meta.capabilities.accounts!,
    ...Object.fromEntries(
      capabilityKeys.map((key) => [
        key,
        {
          available: false,
          reason:
            key === 'assistant'
              ? 'The Assistant is not configured on this demo server.'
              : `Restricted on free hosting (${key.replaceAll('_', ' ')}).`,
          alternative:
            key === 'assistant'
              ? 'Review the figures on the planning and analysis pages.'
              : 'Use the precomputed results.',
        },
      ]),
    ),
  },
  build: { ...meta.build, profile: 'free', compute_mode: 'baked' },
};

function prng(seed: number) {
  let state = seed >>> 0;
  return () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}
function hash(text: string) {
  let value = 2166136261;
  for (const character of text)
    value = Math.imul(value ^ character.charCodeAt(0), 16777619);
  return value >>> 0;
}
const random = prng(42);
const costs = [2500, 5000, 8000, 10000, 20000, 40000];
export const products: Product[] = destinations.flatMap((destination, index) =>
  (['hotel_room', 'flight_block'] as const).map((kind, k) => ({
    product_id: `${destination.destination_id}-${kind}`,
    kind,
    name:
      kind === 'hotel_room'
        ? `${destination.name} ${index % 2 ? 'Grand' : 'Coast'} · Deluxe`
        : `Delhi → ${destination.airport} · Economy`,
    destination_id: destination.destination_id,
    supplier_id: `supplier-${index * 2 + k}`,
    supplier_name:
      kind === 'hotel_room'
        ? `${destination.name} Hospitality`
        : `${destination.name} Air Partners`,
    star_band: kind === 'hotel_room' ? 4 : null,
    room_type: kind === 'hotel_room' ? 'Deluxe' : null,
    origin: kind === 'flight_block' ? 'DEL' : null,
    capacity: 50_000,
    base_rate: costs[Math.floor(random() * costs.length)]!,
    lot_size: 1,
    min_units: 1,
  })),
);
const reasonPool: components['schemas']['ReasonCode'][] = [
  { code: 'DEMAND_SURGE', label: 'Demand above the seasonal baseline' },
  { code: 'SELLOUT_HISTORY', label: 'Sold out 3 of the last 4 years' },
  { code: 'RATE_BELOW_CURVE', label: 'Buy rate below the forecast curve' },
  { code: 'EVENT', label: 'Holiday and event demand' },
  { code: 'SAFE_SALVAGE', label: 'Supplier buyback limits downside' },
  { code: 'HIGH_MARGIN', label: 'Strong expected contribution margin' },
];
export const mockOffers = products.flatMap((product, index) =>
  [0, 1].map((slot) => {
    const date = new Date('2026-11-30T00:00:00Z');
    date.setUTCDate(date.getUTCDate() + ((index * 3 + slot * 7) % 18) * 7);
    return {
      product,
      travel_week: date.toISOString().slice(0, 10),
      offer_id: `offer-${product.product_id}-${date.toISOString().slice(0, 10)}`,
      buy_by: '2026-11-23',
      available_units: product.capacity,
      margin: 0.15 + random() * 0.2,
      probability: 0.55 + random() * 0.4,
      sales: 0.87 + random() * 0.08,
      salvage: 0.6 + random() * 0.2,
      reason: reasonPool[(index + slot) % reasonPool.length]!,
    };
  }),
);

export function normalizeRequest(request: PlanInput): PlanRequest {
  return {
    budget: request.budget,
    mode: request.mode ?? 'fast',
    risk_aversion: request.risk_aversion ?? 0.5,
    alpha: request.alpha ?? 0.95,
    max_destination_share: request.max_destination_share ?? 0.25,
    max_supplier_share: request.max_supplier_share ?? 0.2,
    destination_ids: request.destination_ids
      ? [...new Set(request.destination_ids)].sort()
      : null,
    kinds: request.kinds ? [...new Set(request.kinds)].sort() : null,
    horizon_start: request.horizon_start ?? null,
    horizon_end: request.horizon_end ?? null,
    include_offer_ids:
      request.include_offer_ids == null
        ? null
        : [...new Set(request.include_offer_ids)].sort(),
    exclude_offer_ids:
      request.exclude_offer_ids == null
        ? null
        : [...new Set(request.exclude_offer_ids)].sort(),
    locked_quantities:
      request.locked_quantities == null
        ? null
        : Object.fromEntries(
            Object.entries(request.locked_quantities).sort(([a], [b]) =>
              a.localeCompare(b),
            ),
          ),
  };
}

function candidateOffers(request: PlanRequest) {
  return mockOffers.filter(
    ({ product, travel_week }) =>
      (!request.destination_ids ||
        request.destination_ids.includes(product.destination_id)) &&
      (!request.kinds || request.kinds.includes(product.kind)) &&
      travel_week >= (request.horizon_start ?? meta.dataset.horizon_start) &&
      travel_week <= (request.horizon_end ?? meta.dataset.horizon_end),
  );
}

type MockOffer = (typeof mockOffers)[number];
function eligibleOffers(
  request: PlanRequest,
  candidates = candidateOffers(request),
) {
  return candidates.filter(
    ({ offer_id }) =>
      (request.include_offer_ids == null ||
        request.include_offer_ids.includes(offer_id)) &&
      !request.exclude_offer_ids?.includes(offer_id),
  );
}

/** Checks the mock catalog and the INR capacity of explicit whole-lot locks. */
export function mockOfferControlError(input: PlanInput, budgetMultiplier = 1) {
  const request = normalizeRequest(input);
  const ids = new Set(mockOffers.map((offer) => offer.offer_id));
  for (const [field, values] of [
    ['include_offer_ids', request.include_offer_ids ?? []],
    ['exclude_offer_ids', request.exclude_offer_ids ?? []],
    ['locked_quantities', Object.keys(request.locked_quantities ?? {})],
  ] as const) {
    const unknown = values.find((id) => !ids.has(id));
    if (unknown)
      return `${field} contains an unknown or closed offer: ${unknown}`;
  }
  const offers = new Map(
    eligibleOffers(request).map((offer) => [offer.offer_id, offer]),
  );
  const budget = request.budget * budgetMultiplier;
  const destinations = new Map<string, number>();
  const suppliers = new Map<string, number>();
  let spent = 0;
  for (const [id, quantity] of Object.entries(
    request.locked_quantities ?? {},
  )) {
    const offer = offers.get(id);
    if (!offer)
      return `locked_quantities must identify eligible candidates: ${id}`;
    const { product, available_units } = offer;
    if (
      !Number.isInteger(quantity) ||
      quantity < 0 ||
      quantity % product.lot_size !== 0
    )
      return `locked_quantities for ${id} must be a nonnegative multiple of its lot size (${product.lot_size})`;
    const floor = quantity ? Math.max(quantity, product.min_units) : 0;
    if (floor > available_units)
      return `locked_quantities for ${id} exceeds available units`;
    const cost = floor * product.base_rate;
    spent += cost;
    destinations.set(
      product.destination_id,
      (destinations.get(product.destination_id) ?? 0) + cost,
    );
    suppliers.set(
      product.supplier_id,
      (suppliers.get(product.supplier_id) ?? 0) + cost,
    );
  }
  if (spent > budget) return 'locked_quantities exceeds the budget';
  if (
    [...destinations.values()].some(
      (value) => value > budget * request.max_destination_share,
    )
  )
    return 'locked_quantities exceeds max_destination_share';
  if (
    [...suppliers.values()].some(
      (value) => value > budget * request.max_supplier_share,
    )
  )
    return 'locked_quantities exceeds max_supplier_share';
  return undefined;
}

function controlledQuantities(request: PlanRequest, offers: MockOffer[]) {
  const quantities = new Map<string, number>();
  const destinations = new Map<string, number>();
  const suppliers = new Map<string, number>();
  let remaining = request.budget;
  const reserve = (offer: MockOffer, units: number) => {
    const { product, offer_id } = offer;
    const cost = units * product.base_rate;
    quantities.set(offer_id, (quantities.get(offer_id) ?? 0) + units);
    remaining -= cost;
    destinations.set(
      product.destination_id,
      (destinations.get(product.destination_id) ?? 0) + cost,
    );
    suppliers.set(
      product.supplier_id,
      (suppliers.get(product.supplier_id) ?? 0) + cost,
    );
  };
  for (const offer of offers)
    reserve(offer, request.locked_quantities?.[offer.offer_id] ?? 0);
  const target = (request.budget * 0.94) / Math.max(1, offers.length);
  for (const offer of offers) {
    const { product, offer_id, available_units } = offer;
    const room = Math.min(
      remaining,
      request.budget * request.max_destination_share -
        (destinations.get(product.destination_id) ?? 0),
      request.budget * request.max_supplier_share -
        (suppliers.get(product.supplier_id) ?? 0),
      target,
    );
    const units = Math.min(
      available_units - (quantities.get(offer_id) ?? 0),
      Math.floor(room / product.base_rate),
    );
    reserve(
      offer,
      Math.max(0, Math.floor(units / product.lot_size) * product.lot_size),
    );
  }
  return quantities;
}

function diagnostics(
  request: PlanRequest,
  candidates: MockOffer[],
  lines: PlanLine[],
  spend: number,
): Pick<PlanResponse, 'constraints' | 'excluded'> {
  const byDestination = new Map<string, number>();
  const bySupplier = new Map<string, number>();
  const bought = new Set<string>();
  const availability = new Map(
    candidates.map((offer) => [offer.offer_id, offer.available_units]),
  );
  for (const line of lines) {
    bought.add(line.offer_id);
    byDestination.set(
      line.destination_id,
      (byDestination.get(line.destination_id) ?? 0) + line.spend,
    );
    bySupplier.set(
      line.supplier_id,
      (bySupplier.get(line.supplier_id) ?? 0) + line.spend,
    );
  }
  const atLimit = lines.filter(
    (line) => line.quantity === availability.get(line.offer_id),
  ).length;
  const row = (
    name: PlanResponse['constraints'][number]['name'],
    limit: number,
    used: number,
    detail: string,
    binding = limit > 0 && Math.abs(limit - used) < 1e-7,
  ) => ({ name, limit, used, slack: limit - used, detail, binding });
  const open = new Set(
    eligibleOffers(request, candidates).map((offer) => offer.offer_id),
  );
  return {
    constraints: [
      row('budget', request.budget, spend, 'Acquisition spend in INR.'),
      row(
        'destination_share',
        request.max_destination_share,
        Math.max(0, ...byDestination.values()) / request.budget,
        'Largest destination spend as a fraction of the maximum budget.',
      ),
      row(
        'supplier_share',
        request.max_supplier_share,
        Math.max(0, ...bySupplier.values()) / request.budget,
        'Largest supplier spend as a fraction of the maximum budget.',
      ),
      row(
        'offer_availability',
        lines.length,
        atLimit,
        'Purchased lines at their available-units limit.',
        atLimit > 0,
      ),
      row(
        'lot_rounding',
        request.budget - spend,
        0,
        'No smaller profitable block was identified.',
        false,
      ),
    ],
    excluded: candidates
      .filter((offer) => !bought.has(offer.offer_id))
      .sort((a, b) => b.probability * b.margin - a.probability * a.margin)
      .slice(0, 50)
      .map((offer) => ({
        offer_id: offer.offer_id,
        product_id: offer.product.product_id,
        product_name: offer.product.name,
        destination_name: destinations.find(
          (item) => item.destination_id === offer.product.destination_id,
        )!.name,
        supplier_name: offer.product.supplier_name,
        kind: offer.product.kind,
        travel_week: offer.travel_week,
        unit_cost: offer.product.base_rate,
        expected_unit_margin: Math.round(
          offer.product.base_rate * offer.margin,
        ),
        reason: !open.has(offer.offer_id) ? 'excluded_by_request' : 'other',
        detail: open.has(offer.offer_id)
          ? 'The final allocation did not purchase this offer.'
          : 'This offer is outside the selected offer controls.',
      })),
  };
}

/** Creates a deterministic INR plan from a fixed 48-offer catalog; integer blocks keep concentration caps valid against actual spend. */
export function mockPlan(input: PlanInput): PlanResponse {
  const request = normalizeRequest(input);
  const candidates = candidateOffers(request);
  const selected = eligibleOffers(request, candidates);
  const controlled =
    request.include_offer_ids !== null ||
    Boolean(request.exclude_offer_ids?.length) ||
    Boolean(Object.keys(request.locked_quantities ?? {}).length)
      ? controlledQuantities(request, selected)
      : undefined;
  const groups = destinations
    .map((destination) => ({
      destination,
      offers: selected.filter(
        ({ product }) => product.destination_id === destination.destination_id,
      ),
    }))
    .filter(({ offers }) => offers.length);
  const id = hash(JSON.stringify(request)).toString(16).padStart(8, '0');
  const lines: PlanLine[] = [];
  const feasible =
    groups.length > 0 &&
    1 / groups.length <= (request.max_destination_share ?? 0.25);
  const blocksPerDestination = feasible
    ? Math.floor((request.budget * 0.94) / groups.length / 40000)
    : 0;
  // Begin with equal feasible blocks, then move blocks toward higher opportunity
  // weights without changing the total spend or breaching a destination cap.
  const totalBlocks = blocksPerDestination * groups.length;
  const cap = Math.floor(
    totalBlocks * (request.max_destination_share ?? 0.25) + 1e-9,
  );
  const weights = groups.map(
    ({ destination }) => 0.8 + (hash(destination.destination_id) % 90) / 100,
  );
  const totalWeight = weights.reduce((sum, weight) => sum + weight, 0);
  const targets = weights.map((weight) =>
    Math.min(cap, Math.floor((totalBlocks * weight) / totalWeight)),
  );
  const quotas = groups.map(() => blocksPerDestination);
  for (let recipient = 0; recipient < groups.length; recipient++) {
    for (let donor = 0; donor < groups.length; donor++) {
      const transfer = Math.max(
        0,
        Math.min(
          targets[recipient]! - quotas[recipient]!,
          quotas[donor]! - targets[donor]!,
        ),
      );
      quotas[recipient]! += transfer;
      quotas[donor]! -= transfer;
    }
  }
  for (const [groupIndex, { destination, offers }] of groups.entries()) {
    const destinationBlocks = quotas[groupIndex]!;
    offers.forEach((offer, index) => {
      const { product } = offer;
      const blocks =
        Math.floor(destinationBlocks / offers.length) +
        (index < destinationBlocks % offers.length ? 1 : 0);
      const quantity =
        controlled?.get(offer.offer_id) ?? (blocks * 40000) / product.base_rate;
      if (quantity === 0) return;
      const spend = quantity * product.base_rate;
      const selling_price = Math.round(
        (product.base_rate / (1 - offer.margin)) *
          (request.mode === 'exact'
            ? 0.988 - 0.008 * request.risk_aversion
            : 1),
      );
      const salvage_value = Math.round(product.base_rate * offer.salvage);
      const expected_sales = quantity * offer.sales;
      lines.push({
        line_id: `${id}-${product.product_id}-${offer.travel_week}`,
        product_id: product.product_id,
        product_name: product.name,
        kind: product.kind,
        destination_id: destination.destination_id,
        destination_name: destination.name,
        supplier_id: product.supplier_id,
        supplier_name: product.supplier_name,
        travel_week: offer.travel_week,
        offer_id: offer.offer_id,
        buy_by: offer.buy_by,
        ...quoteDeadline(offer.buy_by, meta.dataset.as_of),
        quantity,
        lot_size: product.lot_size,
        unit_cost: product.base_rate,
        selling_price,
        salvage_value,
        spend,
        demand_p10: Math.round(quantity * 0.72),
        demand_p50: Math.round(quantity * 1.12),
        demand_p90: Math.round(quantity * 1.65),
        expected_sales,
        expected_profit:
          expected_sales * selling_price +
          (quantity - expected_sales) * salvage_value -
          spend,
        sell_through_probability: offer.probability,
        critical_ratio:
          (selling_price - product.base_rate) / (selling_price - salvage_value),
        reasons:
          offer.reason.code === 'SAFE_SALVAGE'
            ? [offer.reason]
            : [offer.reason, reasonPool[4]!],
      });
    });
  }
  // A supplier cap can make a selected subset infeasible too. Return an honest empty plan.
  const preliminarySpend = lines.reduce((sum, line) => sum + line.spend, 0);
  const supplierSpend = new Map<string, number>();
  for (const line of lines)
    supplierSpend.set(
      line.supplier_id,
      (supplierSpend.get(line.supplier_id) ?? 0) + line.spend,
    );
  if (
    !controlled &&
    [...supplierSpend.values()].some(
      (spend) =>
        spend > preliminarySpend * (request.max_supplier_share ?? 0.2) + 0.01,
    )
  )
    lines.length = 0;
  const sum = (value: (line: PlanLine) => number) =>
    lines.reduce((total, line) => total + value(line), 0);
  const spend = sum((line) => line.spend);
  const units = sum((line) => line.quantity);
  const sold = sum((line) => line.expected_sales);
  const profit = sum((line) => line.expected_profit);
  const allocate = (
    key: (line: PlanLine) => string,
    label: (line: PlanLine) => string,
  ) => {
    const slices = new Map<string, components['schemas']['AllocationSlice']>();
    for (const line of lines) {
      const slice = slices.get(key(line)) ?? {
        key: key(line),
        label: label(line),
        spend: 0,
        units: 0,
        expected_profit: 0,
      };
      slice.spend += line.spend;
      slice.units += line.quantity;
      slice.expected_profit += line.expected_profit;
      slices.set(slice.key, slice);
    }
    return [...slices.values()].sort(
      (a, b) => b.spend - a.spend || a.key.localeCompare(b.key),
    );
  };
  return {
    plan_id: `mock-${id}`,
    as_of: meta.dataset.as_of,
    status_as_of: meta.dataset.as_of,
    created_at: '2026-11-20T06:00:00Z',
    request,
    metrics: {
      budget: request.budget,
      spend,
      budget_utilization: spend / request.budget,
      expected_revenue: spend + profit,
      expected_profit: profit,
      expected_roi: spend ? profit / spend : null,
      units_bought: units,
      expected_units_sold: sold,
      expected_sell_through: units ? sold / units : 0,
      expected_unsold_units: units - sold,
      expected_unsold_cost: sum(
        (line) => (line.quantity - line.expected_sales) * line.unit_cost,
      ),
      expected_lost_sales_units: sum((line) =>
        Math.max(0, line.demand_p50 - line.quantity),
      ),
      candidates_considered: selected.length,
      lines: lines.length,
      method: request.mode === 'exact' ? 'milp_cvar' : 'greedy_lagrangian',
      solve_ms: request.mode === 'exact' ? 4000 : 142,
      var_95:
        request.mode === 'exact'
          ? (spend * 0.075) / (1 + request.risk_aversion * 1.5)
          : null,
      cvar_95:
        request.mode === 'exact'
          ? (spend * 0.11) / (1 + request.risk_aversion * 1.5)
          : null,
      prob_loss:
        request.mode === 'exact' && spend
          ? 0.14 / (1 + request.risk_aversion * 2)
          : request.mode === 'exact'
            ? 0
            : null,
    },
    allocation: {
      by_destination: allocate(
        (l) => l.destination_id,
        (l) => l.destination_name,
      ),
      by_kind: allocate(
        (l) => l.kind,
        (l) => (l.kind === 'hotel_room' ? 'Hotel rooms' : 'Flight blocks'),
      ),
      by_week: allocate(
        (l) => l.travel_week,
        (l) => l.travel_week,
      ),
    },
    lines,
    solver:
      request.mode === 'exact'
        ? {
            requested: 'exact',
            actual: 'milp_cvar',
            status: 'optimal',
            gap: 0.0004,
            time_limit_s: 20,
            fallback_reason: null,
          }
        : {
            requested: 'fast',
            actual: 'greedy_lagrangian',
            status: 'heuristic',
            gap: null,
            time_limit_s: null,
            fallback_reason: null,
          },
    empty_reason: lines.length ? null : 'no_allocation_selected',
    ...diagnostics(request, candidates, lines, spend),
  };
}
