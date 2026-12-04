import { tailLossLabel } from '@/lib/glossary';
import type { PlanLine, PlanResponse } from '@/api/types';
import { encodeCsv, type CsvCell } from '@/lib/csv';
import { formatNumber } from '@/lib/format';
import { solverLabel } from '@/lib/solver';
import type { PlanLibraryEntry } from '@/lib/plan-library';

const kindNames: Record<PlanLine['kind'], string> = {
  hotel_room: 'Hotel room',
  flight_block: 'Flight block',
};

type Value = string | number | null;
type MetricFormat = 'money' | 'percent' | 'number';
type Setting = {
  label: string;
  a: Value;
  b: Value;
  format?: MetricFormat;
};

const values = <T extends string>(
  items: T[] | null,
  label: (item: T) => string = (item) => item,
) =>
  items === null
    ? 'All'
    : [...new Set(items)].sort().map(label).join(', ') || 'None';

function shortlist(ids: PlanResponse['request']['include_offer_ids']) {
  if (ids == null) return 'All';
  const distinct = [...new Set(ids)].sort();
  return distinct.length
    ? `${formatNumber(distinct.length)} ${distinct.length === 1 ? 'offer' : 'offers'} · ${distinct.join(', ')}`
    : '0 offers';
}

function locks(quantities: PlanResponse['request']['locked_quantities']) {
  return (
    Object.entries(quantities ?? {})
      .filter(([, units]) => units > 0)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([id, units]) => `${id} · ${formatNumber(units)} units`)
      .join(', ') || 'None'
  );
}

function settings(a: PlanResponse, b: PlanResponse): Setting[] {
  const x = a.request;
  const y = b.request;
  return [
    { label: 'Maximum budget', a: x.budget, b: y.budget, format: 'money' },
    { label: 'Mode', a: x.mode, b: y.mode },
    {
      label: 'Risk aversion',
      a: x.risk_aversion,
      b: y.risk_aversion,
      format: 'number',
    },
    { label: 'CVaR confidence', a: x.alpha, b: y.alpha, format: 'percent' },
    {
      label: 'Destination share cap',
      a: x.max_destination_share,
      b: y.max_destination_share,
      format: 'percent',
    },
    {
      label: 'Supplier share cap',
      a: x.max_supplier_share,
      b: y.max_supplier_share,
      format: 'percent',
    },
    {
      label: 'Destination filter',
      a: values(x.destination_ids),
      b: values(y.destination_ids),
    },
    {
      label: 'Kind filter',
      a: values(x.kinds, (kind) => kindNames[kind]),
      b: values(y.kinds, (kind) => kindNames[kind]),
    },
    {
      label: 'First travel week',
      a: x.horizon_start ?? 'Any',
      b: y.horizon_start ?? 'Any',
    },
    {
      label: 'Last travel week',
      a: x.horizon_end ?? 'Any',
      b: y.horizon_end ?? 'Any',
    },
    {
      label: 'Shortlist',
      a: shortlist(x.include_offer_ids),
      b: shortlist(y.include_offer_ids),
    },
    {
      label: 'Excluded offers',
      a: values(x.exclude_offer_ids ?? []),
      b: values(y.exclude_offer_ids ?? []),
    },
    {
      label: 'Quantity locks',
      a: locks(x.locked_quantities),
      b: locks(y.locked_quantities),
    },
    {
      label: 'Solver status',
      a: solverLabel(a.solver),
      b: solverLabel(b.solver),
    },
  ];
}

function isExact(plan: PlanResponse) {
  return (
    plan.solver.actual === 'milp_cvar' &&
    (plan.solver.status === 'optimal' || plan.solver.status === 'feasible')
  );
}

type NumericComparison = {
  label: string;
  a: number | null;
  b: number | null;
  delta: number | null;
  format: MetricFormat;
};

function numeric(
  label: string,
  a: number | null | undefined,
  b: number | null | undefined,
  format: MetricFormat,
): NumericComparison {
  return {
    label,
    a: a ?? null,
    b: b ?? null,
    delta: a != null && b != null ? b - a : null,
    format,
  };
}

function metrics(a: PlanResponse, b: PlanResponse) {
  const x = a.metrics;
  const y = b.metrics;
  const rows = [
    numeric('Spend', x.spend, y.spend, 'money'),
    numeric('Expected profit', x.expected_profit, y.expected_profit, 'money'),
    numeric('Expected ROI', x.expected_roi, y.expected_roi, 'percent'),
    numeric(
      'Expected sell-through',
      x.expected_sell_through,
      y.expected_sell_through,
      'percent',
    ),
  ];
  if (isExact(a) && isExact(b))
    rows.push(
      numeric(tailLossLabel, x.cvar_95, y.cvar_95, 'money'),
      numeric('Probability of loss', x.prob_loss, y.prob_loss, 'percent'),
    );
  return rows;
}

type Slice = PlanResponse['allocation']['by_destination'][number];
function allocation(a: Slice[], b: Slice[]) {
  const left = new Map(a.map((slice) => [slice.key, slice]));
  const right = new Map(b.map((slice) => [slice.key, slice]));
  return [...new Set([...left.keys(), ...right.keys()])]
    .map((key) => {
      const x = left.get(key);
      const y = right.get(key);
      return {
        key,
        ...numeric(y?.label ?? x!.label, x?.spend ?? 0, y?.spend ?? 0, 'money'),
      };
    })
    .sort(
      (x, y) => x.label.localeCompare(y.label) || x.key.localeCompare(y.key),
    );
}

const toPaise = (value: number) => Math.round(value * 100);

function groupLines(lines: PlanLine[]) {
  const groups = new Map<
    string,
    { line: PlanLine; quantity: number; paise: number }
  >();
  for (const line of lines) {
    const key = JSON.stringify([
      line.offer_id,
      line.product_id,
      line.supplier_id,
      line.travel_week,
    ]);
    const existing = groups.get(key);
    groups.set(key, {
      line,
      quantity: (existing?.quantity ?? 0) + line.quantity,
      paise: (existing?.paise ?? 0) + toPaise(line.spend),
    });
  }
  return groups;
}

type LineStatus =
  'Added' | 'Removed' | 'Quantity changed' | 'Spend changed' | 'Unchanged';

function compareLines(a: PlanResponse, b: PlanResponse) {
  const left = groupLines(a.lines);
  const right = groupLines(b.lines);
  const rows = [...new Set([...left.keys(), ...right.keys()])].map((key) => {
    const x = left.get(key);
    const y = right.get(key);
    const line = (y ?? x)!.line;
    const aQuantity = x?.quantity ?? 0;
    const bQuantity = y?.quantity ?? 0;
    const aPaise = x?.paise ?? 0;
    const bPaise = y?.paise ?? 0;
    const status: LineStatus = !x
      ? 'Added'
      : !y
        ? 'Removed'
        : aQuantity !== bQuantity
          ? 'Quantity changed'
          : aPaise !== bPaise
            ? 'Spend changed'
            : 'Unchanged';
    return {
      key,
      line,
      status,
      aQuantity,
      bQuantity,
      aSpend: aPaise / 100,
      bSpend: bPaise / 100,
      delta: (bPaise - aPaise) / 100,
    };
  });
  const sums = { a: 0, b: 0, unchanged: 0, count: 0 };
  for (const row of rows) {
    sums.a += toPaise(row.aSpend);
    sums.b += toPaise(row.bSpend);
    if (row.status === 'Unchanged') {
      sums.unchanged += toPaise(row.aSpend);
      sums.count++;
    }
  }
  return {
    changed: rows.filter((row) => row.status !== 'Unchanged'),
    unchanged: sums.unchanged / 100,
    unchangedCount: sums.count,
    totalA: sums.a / 100,
    totalB: sums.b / 100,
    delta: (sums.b - sums.a) / 100,
    differenceA: (toPaise(a.metrics.spend) - sums.a) / 100,
    differenceB: (toPaise(b.metrics.spend) - sums.b) / 100,
  };
}

function datasetLabel(dataset: PlanLibraryEntry['dataset']) {
  if (!dataset) return 'Unavailable';
  return `${dataset.simulated ? 'Simulated' : 'Imported'} · ${dataset.simulated ? dataset.preset : dataset.source}`;
}

/** Uses stable offer identity across plans; line-spend totals and deltas reconcile in paise. */
export function comparePlans(
  a: PlanResponse,
  b: PlanResponse,
  originA?: PlanLibraryEntry['dataset'],
  originB?: PlanLibraryEntry['dataset'],
) {
  const warnings: string[] = [];
  if (!originA || !originB)
    warnings.push(
      'Dataset and as-of comparability could not be verified for these plans.',
    );
  else {
    if (
      originA.config_hash !== originB.config_hash ||
      originA.seed !== originB.seed ||
      originA.preset !== originB.preset ||
      originA.source !== originB.source ||
      (originA.generated_at != null &&
        originB.generated_at != null &&
        originA.generated_at !== originB.generated_at) ||
      originA.simulated !== originB.simulated
    )
      warnings.push('These plans use different datasets.');
    if (originA.as_of !== originB.as_of)
      warnings.push('These plans use different as-of dates.');
  }
  if (a.request.mode !== b.request.mode)
    warnings.push('These plans use different planning modes.');
  return {
    a: a.plan_id,
    b: b.plan_id,
    originA,
    originB,
    warnings,
    settings: [
      { label: 'Dataset', a: datasetLabel(originA), b: datasetLabel(originB) },
      { label: 'As of', a: originA?.as_of ?? null, b: originB?.as_of ?? null },
      ...settings(a, b),
    ] satisfies Setting[],
    metrics: metrics(a, b),
    destinations: allocation(
      a.allocation.by_destination,
      b.allocation.by_destination,
    ),
    kinds: allocation(a.allocation.by_kind, b.allocation.by_kind),
    lines: compareLines(a, b),
  };
}

export type PlanComparison = ReturnType<typeof comparePlans>;

export function comparisonCsv(comparison: PlanComparison) {
  const {
    a,
    b,
    originA,
    originB,
    warnings,
    settings,
    metrics,
    destinations,
    kinds,
    lines,
  } = comparison;
  const numericRow = (row: NumericComparison): CsvCell[] => [
    row.format === 'money' ? row.label + ' (INR)' : row.label,
    row.a ?? '',
    row.b ?? '',
    row.delta ?? '',
  ];
  return encodeCsv([
    ['Plan A', a],
    ['Plan B', b],
    [
      'Dataset fingerprint',
      originA?.config_hash ?? '',
      originB?.config_hash ?? '',
    ],
    ['Dataset seed', originA?.seed ?? '', originB?.seed ?? ''],
    ...warnings.map((warning) => ['Warning', warning]),
    [],
    ['Request settings', 'Plan A', 'Plan B', 'Status'],
    ...settings.map((row) => [
      row.label,
      row.a ?? '',
      row.b ?? '',
      row.a === row.b ? '' : 'Different',
    ]),
    [],
    ['Metric (rates as fractions)', 'Plan A', 'Plan B', 'B minus A'],
    ...metrics.map(numericRow),
    [],
    [
      'Allocation by destination',
      'Plan A (INR)',
      'Plan B (INR)',
      'B minus A (INR)',
    ],
    ...destinations.map(numericRow),
    [],
    ['Allocation by kind', 'Plan A (INR)', 'Plan B (INR)', 'B minus A (INR)'],
    ...kinds.map(numericRow),
    [],
    [
      'Line status',
      'Offer ID',
      'Product',
      'Supplier',
      'Travel week',
      'A quantity',
      'B quantity',
      'A spend (INR)',
      'B spend (INR)',
      'B minus A (INR)',
    ],
    ...lines.changed.map(
      ({ status, line, aQuantity, bQuantity, aSpend, bSpend, delta }) => [
        status,
        line.offer_id,
        line.product_name,
        line.supplier_name,
        line.travel_week,
        aQuantity,
        bQuantity,
        aSpend,
        bSpend,
        delta,
      ],
    ),
    [
      'Unchanged lines subtotal',
      '',
      '',
      '',
      '',
      '',
      '',
      lines.unchanged,
      lines.unchanged,
      0,
    ],
    [
      'Total line spend',
      '',
      '',
      '',
      '',
      '',
      '',
      lines.totalA,
      lines.totalB,
      lines.delta,
    ],
    [
      'Plan spend less line spend',
      '',
      '',
      '',
      '',
      '',
      '',
      lines.differenceA,
      lines.differenceB,
    ],
  ]);
}
