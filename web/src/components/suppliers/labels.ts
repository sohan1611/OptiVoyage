import type { SupplierScorecard } from '@/api/types';
import { formatNumber } from '@/lib/format';

export function kindLabel(kind: string) {
  if (kind === 'hotel_room') return 'Hotel rooms';
  if (kind === 'flight_block') return 'Flight seats';
  return kind;
}

export function availableUnits(units: SupplierScorecard['available_units']) {
  return Object.entries(units)
    .map(
      ([kind, units]) =>
        formatNumber(units) +
        ' ' +
        (kind === 'hotel_room'
          ? 'room-nights'
          : kind === 'flight_block'
            ? 'seats'
            : kind),
    )
    .join(' · ');
}
