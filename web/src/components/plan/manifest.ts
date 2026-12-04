import { deadlineLabels } from '@/lib/order-deadline';
import type { MetaResponse, PlanLine, PlanResponse } from '@/api/types';
import { downloadCsv, encodeCsv, type CsvCell } from '@/lib/csv';
import { simulationLabel } from '@/lib/provenance';

/** Groups plan lines by supplier and reconciles the manifest to plan spend in INR. */
export function buildManifest(plan: PlanResponse, meta?: MetaResponse) {
  const bySupplier = new Map<string, PlanLine[]>();
  for (const line of plan.lines) {
    const group = bySupplier.get(line.supplier_id) ?? [];
    group.push(line);
    bySupplier.set(line.supplier_id, group);
  }
  const rows: CsvCell[][] = [
    ['DRAFT — simulated plan, not a purchase order'],
    [simulationLabel(meta)],
    ['Plan', plan.plan_id],
    [
      'Row',
      'Supplier',
      'Offer',
      'Product',
      'Destination',
      'Kind',
      'Travel week',
      'Quantity',
      'Unit cost (INR)',
      'Line total (INR)',
      'Quote expiry Monday',
      'Order by',
      'Deadline status',
      'Lot size',
      'Payment terms',
      'Release terms',
      'Reconciliation',
    ],
  ];
  // Sum the plan's currency amounts in paise to avoid floating-point drift.
  let totalPaise = 0;
  for (const [, lines] of [...bySupplier].sort(([a], [b]) =>
    a.localeCompare(b),
  )) {
    const supplier = lines[0]!.supplier_name;
    let subtotalPaise = 0;
    for (const line of lines) {
      const paise = Math.round(line.spend * 100);
      subtotalPaise += paise;
      rows.push([
        'Buy line',
        supplier,
        line.offer_id,
        line.product_name,
        line.destination_name,
        line.kind,
        line.travel_week,
        line.quantity,
        line.unit_cost,
        paise / 100,
        line.buy_by,
        line.order_deadline,
        deadlineLabels[line.deadline_status],
        line.lot_size,
        'not modeled',
        'not modeled',
      ]);
    }
    totalPaise += subtotalPaise;
    rows.push([
      'Supplier subtotal',
      supplier,
      '',
      '',
      '',
      '',
      '',
      '',
      '',
      subtotalPaise / 100,
    ]);
  }
  const difference = Math.round(plan.metrics.spend * 100) - totalPaise;
  rows.push([
    'Plan spend reconciliation',
    '',
    '',
    '',
    '',
    '',
    '',
    '',
    '',
    plan.metrics.spend,
    '',
    '',
    '',
    '',
    '',
    '',
    difference === 0
      ? 'Reconciled'
      : `Difference between plan and line totals (INR): ${difference / 100}`,
  ]);
  return encodeCsv(rows);
}

export function downloadManifest(plan: PlanResponse, meta?: MetaResponse) {
  downloadCsv(
    `optivoyage-draft-${plan.plan_id}.csv`,
    buildManifest(plan, meta),
  );
}
