import { format, parseISO } from 'date-fns';
import type { MetaResponse } from '@/api/types';

export const simulationDescription =
  'Synthetic market twin. The inventory is simulated and separate from live TBO inventory. Financial results come from the model, with no realized commercial returns.';

export const temporaryStorage = 'The demo server’s storage resets on restart.';

export const importedDescription =
  'Imported dataset. Figures come from the imported records and the model; they are not realized commercial returns.';

/** Labels results with the dataset kind, preset or source, and decision date. */
export function simulationLabel(meta?: MetaResponse) {
  if (!meta) return 'Simulated data · dataset details unavailable';
  const { preset, as_of, simulated, source } = meta.dataset;
  const asOf = format(parseISO(as_of), 'dd MMM yyyy');
  return simulated
    ? `Simulated data · ${preset} · as of ${asOf}`
    : `Imported data · ${source} · as of ${asOf}`;
}

export const datasetDescription = (meta?: MetaResponse) =>
  meta && !meta.dataset.simulated ? importedDescription : simulationDescription;
