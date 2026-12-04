import { deadlineLabels } from '@/lib/order-deadline';
import type { MetaResponse, PlanLine } from '@/api/types';
import { downloadCsv, encodeCsv } from '@/lib/csv';
import { simulationLabel } from '@/lib/provenance';

const columns = [
  ['line_id', 'Line ID'],
  ['destination_name', 'Destination'],
  ['product_name', 'Product'],
  ['kind', 'Kind'],
  ['travel_week', 'Travel week'],
  ['quantity', 'Quantity'],
  ['unit_cost', 'Unit cost'],
  ['selling_price', 'Sell price'],
  ['spend', 'Spend'],
  ['expected_profit', 'Expected profit'],
  ['sell_through_probability', 'Sell-through probability'],
  ['buy_by', 'Quote expiry Monday'],
  ['order_deadline', 'Order by'],
  ['deadline_status', 'Deadline status'],
  ['supplier_name', 'Supplier'],
  ['salvage_value', 'Salvage value'],
  ['demand_p10', 'Demand P10'],
  ['demand_p50', 'Demand P50'],
  ['demand_p90', 'Demand P90'],
  ['expected_sales', 'Expected sales'],
  ['critical_ratio', 'Critical ratio'],
  ['product_id', 'Product ID'],
  ['destination_id', 'Destination ID'],
  ['supplier_id', 'Supplier ID'],
  ['offer_id', 'Offer ID'],
  ['lot_size', 'Lot size'],
] as const satisfies readonly (readonly [keyof PlanLine, string])[];

/** Builds BOM-prefixed UTF-8 CSV with raw numeric INR values. */
export function buildPlanCsv(lines: PlanLine[], meta?: MetaResponse): string {
  return encodeCsv([
    [simulationLabel(meta)],
    [...columns.map(([, label]) => label), 'Reasons'],
    ...lines.map((line) => [
      ...columns.map(([key]) =>
        key === 'deadline_status'
          ? deadlineLabels[line.deadline_status]
          : line[key],
      ),
      line.reasons
        .map((reason) => `${reason.code}: ${reason.label}`)
        .join('; '),
    ]),
  ]);
}

export function downloadPlanCsv(
  lines: PlanLine[],
  planId: string,
  meta?: MetaResponse,
) {
  downloadCsv(`optivoyage-${planId}.csv`, buildPlanCsv(lines, meta));
}
