import type { PlanLine } from '@/api/types';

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
  ['buy_by', 'Buy by'],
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
function cell(value: string | number) {
  if (typeof value === 'number') return String(value);
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return `"${safe.replaceAll('"', '""')}"`;
}
/** Builds BOM-prefixed UTF-8 CSV; all rupee columns are raw numeric INR values. */
export function buildPlanCsv(lines: PlanLine[]): string {
  return (
    '\uFEFF' +
    [
      columns
        .map(([, label]) => cell(label))
        .concat(cell('Reasons'))
        .join(','),
      ...lines.map((line) =>
        columns
          .map(([key]) => cell(line[key]))
          .concat(
            cell(
              line.reasons
                .map((reason) => `${reason.code}: ${reason.label}`)
                .join('; '),
            ),
          )
          .join(','),
      ),
    ].join('\r\n')
  );
}
export function downloadPlanCsv(lines: PlanLine[], planId: string) {
  const url = URL.createObjectURL(
    new Blob([buildPlanCsv(lines)], { type: 'text/csv;charset=utf-8' }),
  );
  const link = document.createElement('a');
  link.href = url;
  link.download = `optivoyage-${planId}.csv`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
