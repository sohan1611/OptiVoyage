import type { MetaResponse } from '@/api/types';
import { datasetDescription, simulationLabel } from './provenance';

export function downloadFile(filename: string, contents: string, type: string) {
  downloadBlob(filename, new Blob([contents], { type }));
}

export function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/** Reads an attachment filename, preferring the UTF-8 filename* parameter. */
export function attachmentFilename(
  disposition: string | null,
  fallback: string,
) {
  const extended = /(?:^|;)\s*filename\*\s*=\s*UTF-8'[^']*'([^;]*)/i.exec(
    disposition ?? '',
  )?.[1];
  const plain = /(?:^|;)\s*filename\s*=\s*(?:"([^"]*)"|([^;]*))/i.exec(
    disposition ?? '',
  );
  let filename = plain?.[1] ?? plain?.[2];
  if (extended) {
    try {
      filename = decodeURIComponent(extended.trim());
    } catch {
      // A malformed extended parameter can still have a plain alternative.
    }
  }
  return (
    filename
      ?.split(/[\\/]/)
      .at(-1)
      ?.replace(/\p{Cc}/gu, '')
      .trim() || fallback
  );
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
