import { format, parseISO } from 'date-fns';
import type { MetaResponse } from '@/api/types';

export const simulationDescription =
  'Synthetic market twin. The inventory is simulated and separate from live TBO inventory. Financial results come from the model, with no realized commercial returns.';

export const temporaryStorage = 'The demo server’s storage resets on restart.';

/** Labels a simulated result using the dataset’s decision date and preset. */
export function simulationLabel(meta?: MetaResponse) {
  if (!meta) return 'Simulated data · dataset details unavailable';
  const { preset, as_of } = meta.dataset;
  return `Simulated data · ${preset} · as of ${format(parseISO(as_of), 'dd MMM yyyy')}`;
}
