import type {
  ImportedDataset,
  ImportFilePreview,
  ImportPlan,
  ImportSchema,
  ImportValidation,
} from '@/api/types';
import schemaJson from './import-schema.json';

/** The server's real import template, captured from the API for the small preset clock. */
export const importSchema = schemaJson as ImportSchema;
export const importedDatasets: ImportedDataset[] = [];

export function resetImportMocks() {
  importedDatasets.length = 0;
}

const normalize = (value: string) =>
  value.toLowerCase().replace(/[^a-z0-9]/g, '');

/** Minimal CSV reader for fixtures: comma-separated, no quoted fields. */
export function parseCsv(text: string): { header: string[]; rows: string[][] } {
  const [first = '', ...lines] = text.trim().split(/\r?\n/);
  return {
    header: first.split(','),
    rows: lines.filter(Boolean).map((line) => line.split(',')),
  };
}

export function previewFile(name: string, text: string): ImportFilePreview {
  const { header, rows } = parseCsv(text);
  const stem = normalize(name.replace(/\.[^.]+$/, ''));
  let best: { score: number; table: string } | null = null;
  for (const table of importSchema.tables) {
    const targets = new Set(
      table.columns.map((column) => normalize(column.name)),
    );
    const matched = header.filter((column) =>
      targets.has(normalize(column)),
    ).length;
    const score = matched + (stem.includes(normalize(table.name)) ? 100 : 0);
    if (score && (!best || score > best.score))
      best = { score, table: table.name };
  }
  const suggested = best?.table ?? null;
  const canonical = new Map(
    importSchema.tables
      .find((table) => table.name === suggested)
      ?.columns.map((column) => [normalize(column.name), column.name]) ?? [],
  );
  return {
    file: name,
    rows: rows.length,
    columns: header.map((column, index) => ({
      name: column,
      samples: rows.slice(0, 3).map((row) => row[index] ?? ''),
    })),
    suggested_table: suggested,
    suggested_rename: Object.fromEntries(
      header.flatMap((column) => {
        const target = canonical.get(normalize(column));
        return target ? [[column, target]] : [];
      }),
    ),
  };
}

const fingerprint = (name: string, text: string) =>
  Array.from({ length: 64 }, (_, index) =>
    (
      (name.charCodeAt(index % name.length) + text.length + index) %
      16
    ).toString(16),
  ).join('');

/** Deterministic dry run: bookings `units` must be whole numbers; other rows pass. */
export function validateFiles(
  plan: ImportPlan,
  files: ReadonlyMap<string, string>,
): ImportValidation {
  const issues: ImportValidation['issues'] = [];
  const sources: ImportValidation['sources'] = [];
  const rowsByTable = new Map<string, number>();
  for (const [table, mapping] of Object.entries(plan.tables)) {
    let offset = 0;
    for (const file of mapping.files) {
      const { header, rows } = parseCsv(files.get(file) ?? '');
      sources.push({
        table,
        file,
        rows: rows.length,
        sha256: fingerprint(file, files.get(file) ?? ''),
      });
      if (table === 'bookings') {
        const source =
          Object.entries(mapping.rename ?? {}).find(
            ([, target]) => target === 'units',
          )?.[0] ?? 'units';
        const column = header.indexOf(source);
        const bad = rows.flatMap((row, index) =>
          column >= 0 && !/^\d+$/.test(row[column] ?? '')
            ? [offset + index + 1]
            : [],
        );
        if (bad.length)
          issues.push({
            severity: 'error',
            table,
            code: 'type_errors',
            message: `units: ${bad.length} invalid int64 values`,
            rows: bad.slice(0, 5),
          });
      }
      offset += rows.length;
    }
    rowsByTable.set(table, offset);
  }
  for (const table of importSchema.tables)
    if (!plan.tables[table.name] && !table.required)
      issues.push({
        severity: 'warning',
        table: table.name,
        code: 'optional_table',
        message: 'Not supplied; storing a typed empty table',
        rows: [],
      });
  const errors = issues.filter((issue) => issue.severity === 'error').length;
  return {
    valid: errors === 0,
    errors,
    warnings: issues.length - errors,
    history_weeks: 98,
    issues,
    tables: importSchema.tables.map((table) => ({
      table: table.name,
      supplied: Boolean(plan.tables[table.name]),
      rows: rowsByTable.get(table.name) ?? 0,
    })),
    sources,
    coverage: [
      {
        table: 'bookings',
        product_id: 'goa-h01-std',
        completed_stay_weeks: 82,
        event_start: '2025-01-06',
        event_end: '2026-11-16',
        stay_start: '2025-01-13',
        stay_end: '2027-03-29',
      },
    ],
  };
}

export function publishDataset(
  plan: ImportPlan,
  name: string,
  validation: ImportValidation,
): ImportedDataset {
  const hash = validation.sources
    .map((source) => source.sha256.slice(0, 8))
    .join('');
  return {
    name,
    as_of: plan.as_of,
    history_start: plan.history_start,
    horizon_end: plan.horizon_end,
    created_at: '2026-11-30T12:00:00Z',
    content_hash: hash.padEnd(64, '0').slice(0, 64),
    rows: Object.fromEntries(
      validation.tables.map((table) => [table.table, table.rows]),
    ),
    sources: validation.sources,
    active: false,
    activation: `Set OPTIVOYAGE_DATASET=${name} and restart the API to plan on it.`,
  };
}
