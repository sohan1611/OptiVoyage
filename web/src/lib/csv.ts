import { downloadFile } from './download';

export type CsvCell = string | number;

/** Quotes text, neutralizes spreadsheet formulas and leaves numeric values raw. */
export function encodeCsv(rows: readonly (readonly CsvCell[])[]): string {
  return (
    '\uFEFF' +
    rows
      .map((row) =>
        row
          .map((value) => {
            if (typeof value === 'number') return String(value);
            const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
            return `"${safe.replaceAll('"', '""')}"`;
          })
          .join(','),
      )
      .join('\r\n')
  );
}

export function downloadCsv(filename: string, contents: string) {
  downloadFile(filename, contents, 'text/csv;charset=utf-8');
}
