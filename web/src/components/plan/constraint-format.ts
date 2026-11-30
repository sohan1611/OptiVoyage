import type { ConstraintDiagnostic } from '@/api/types';
import { formatINR, formatNumber, formatPct } from '@/lib/format';

export const constraintNames: Record<ConstraintDiagnostic['name'], string> = {
  budget: 'Budget',
  destination_share: 'Destination share cap',
  supplier_share: 'Supplier share cap',
  offer_availability: 'Offer availability',
  lot_rounding: 'Lot rounding',
};

export function formatConstraint(
  name: ConstraintDiagnostic['name'],
  value: number,
) {
  switch (name) {
    case 'destination_share':
    case 'supplier_share':
      return formatPct(value, 2);
    case 'offer_availability':
      return `${formatNumber(value)} ${value === 1 ? 'line' : 'lines'}`;
    default:
      return formatINR(value, { compact: false, decimals: 2 });
  }
}
