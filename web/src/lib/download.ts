import type { MetaResponse } from '@/api/types';
import { datasetDescription, simulationLabel } from './provenance';

export function downloadFile(filename: string, contents: string, type: string) {
  const url = URL.createObjectURL(new Blob([contents], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function downloadSnapshot(
  filename: string,
  snapshot: object,
  meta?: MetaResponse,
) {
  downloadFile(
    filename,
    JSON.stringify(
      {
        provenance: {
          label: simulationLabel(meta),
          description: datasetDescription(meta),
          dataset: meta?.dataset,
          engine_version: meta?.engine_version,
        },
        ...snapshot,
      },
      null,
      2,
    ),
    'application/json;charset=utf-8',
  );
}
