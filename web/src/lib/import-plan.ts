import type {
  ImportColumn,
  ImportFilePreview,
  ImportPlan,
  ImportSchema,
  ImportTable,
} from '@/api/types';

/** A canonical column is filled from a source column, a constant, or left unmapped. */
export type ColumnChoice =
  { source: string } | { constant: string } | { none: true };

export type TableDraft = {
  columns: Record<string, ColumnChoice>;
  dateFormats: Record<string, string>;
  scales: Record<string, string>;
};

export type ImportDraft = {
  history_start: string;
  as_of: string;
  horizon_end: string;
  max_lead_weeks: string;
  /** Uploaded file name to target table; an empty string skips the file. */
  assignments: Record<string, string>;
  tables: Record<string, TableDraft>;
};

const acronyms: Record<string, string> = { fx: 'FX' };

/** Business label for a table or column name: `rate_quotes` → "Rate quotes". */
export function humanize(name: string): string {
  const words = name.split('_').map((word) => acronyms[word] ?? word);
  const first = words[0] ?? '';
  return [
    first.charAt(0).toUpperCase() + first.slice(1),
    ...words.slice(1),
  ].join(' ');
}

export const normalize = (value: string) =>
  value.toLowerCase().replace(/[^a-z0-9]/g, '');

/** Columns found across every file assigned to a table, in upload order. */
export function sourceColumns(
  table: string,
  assignments: Record<string, string>,
  previews: readonly ImportFilePreview[],
): string[] {
  const names = new Set<string>();
  for (const preview of previews)
    if (assignments[preview.file] === table)
      for (const column of preview.columns) names.add(column.name);
  return [...names];
}

function matchColumns(
  table: ImportTable,
  sources: readonly string[],
  keep: Record<string, ColumnChoice> = {},
): Record<string, ColumnChoice> {
  const bySource = new Map(
    sources.map((source) => [normalize(source), source]),
  );
  return Object.fromEntries(
    table.columns.map((column) => {
      const kept = keep[column.name];
      if (kept && (!('source' in kept) || sources.includes(kept.source)))
        return [column.name, kept];
      const source = bySource.get(normalize(column.name));
      return [column.name, source ? { source } : { none: true }];
    }),
  );
}

function rebuildTables(
  draft: ImportDraft,
  schema: ImportSchema,
  previews: readonly ImportFilePreview[],
): Record<string, TableDraft> {
  const tables: Record<string, TableDraft> = {};
  for (const table of schema.tables) {
    const sources = sourceColumns(table.name, draft.assignments, previews);
    if (!sources.length) continue;
    const previous = draft.tables[table.name];
    tables[table.name] = {
      columns: matchColumns(table, sources, previous?.columns),
      dateFormats: previous?.dateFormats ?? {},
      scales: previous?.scales ?? {},
    };
  }
  return tables;
}

/** Starts from the server's template clock and its suggested table for each file. */
export function draftFromPreview(
  schema: ImportSchema,
  previews: readonly ImportFilePreview[],
): ImportDraft {
  const template = schema.template_plan;
  const draft: ImportDraft = {
    history_start: template.history_start,
    as_of: template.as_of,
    horizon_end: template.horizon_end,
    max_lead_weeks: String(template.max_lead_weeks ?? 26),
    assignments: Object.fromEntries(
      previews.map((preview) => [preview.file, preview.suggested_table ?? '']),
    ),
    tables: {},
  };
  return { ...draft, tables: rebuildTables(draft, schema, previews) };
}

export function assignFile(
  draft: ImportDraft,
  schema: ImportSchema,
  previews: readonly ImportFilePreview[],
  file: string,
  table: string,
): ImportDraft {
  const next = {
    ...draft,
    assignments: { ...draft.assignments, [file]: table },
  };
  return { ...next, tables: rebuildTables(next, schema, previews) };
}

export function updateTable(
  draft: ImportDraft,
  table: string,
  change: (current: TableDraft) => TableDraft,
): ImportDraft {
  const current = draft.tables[table];
  if (!current) return draft;
  return { ...draft, tables: { ...draft.tables, [table]: change(current) } };
}

export const isDateColumn = (column: ImportColumn) => column.type === 'date';
export const isNumericColumn = (column: ImportColumn) =>
  column.type === 'integer' || column.type === 'number';

/** Problems that make a dry run pointless; the server still checks every row. */
export function draftProblems(
  draft: ImportDraft,
  schema: ImportSchema,
): string[] {
  const problems: string[] = [];
  const { history_start: start, as_of: asOf, horizon_end: end } = draft;
  if (!start || !asOf || !end || !(start < asOf && asOf < end))
    problems.push('Dates must run history start → as-of date → horizon end.');
  const lead = Number(draft.max_lead_weeks);
  if (!Number.isInteger(lead) || lead < 1)
    problems.push('Longest booking lead must be a whole number of weeks.');
  for (const table of schema.tables) {
    const tableDraft = draft.tables[table.name];
    if (!tableDraft) {
      if (table.required)
        problems.push(`Assign a file to ${humanize(table.name)} (required).`);
      continue;
    }
    const used = new Map<string, string>();
    for (const column of table.columns) {
      const choice = tableDraft.columns[column.name] ?? { none: true };
      if ('none' in choice && column.required)
        problems.push(
          `${humanize(table.name)}: choose a source column or constant for ${column.name}.`,
        );
      if ('constant' in choice && !choice.constant.trim() && column.required)
        problems.push(
          `${humanize(table.name)}: enter a constant for ${column.name}.`,
        );
      if ('source' in choice) {
        const other = used.get(choice.source);
        if (other)
          problems.push(
            `${humanize(table.name)}: “${choice.source}” is mapped to both ${other} and ${column.name}.`,
          );
        used.set(choice.source, column.name);
      }
      const scale = tableDraft.scales[column.name]?.trim();
      if (scale && !(Number(scale) > 0 && Number.isFinite(Number(scale))))
        problems.push(
          `${humanize(table.name)}: scale for ${column.name} must be positive.`,
        );
    }
  }
  return problems;
}

/** The exact plan sent to the dry run and to publication. */
export function buildPlan(draft: ImportDraft): ImportPlan {
  const tables: ImportPlan['tables'] = {};
  for (const [table, tableDraft] of Object.entries(draft.tables)) {
    const files = Object.entries(draft.assignments)
      .filter(([, target]) => target === table)
      .map(([file]) => file);
    if (!files.length) continue;
    const rename: Record<string, string> = {};
    const constants: Record<string, string> = {};
    for (const [column, choice] of Object.entries(tableDraft.columns)) {
      if ('source' in choice) rename[choice.source] = column;
      else if ('constant' in choice && choice.constant.trim())
        constants[column] = choice.constant.trim();
    }
    const dateFormats = Object.fromEntries(
      Object.entries(tableDraft.dateFormats).filter(([, value]) =>
        value.trim(),
      ),
    );
    const scale = Object.fromEntries(
      Object.entries(tableDraft.scales)
        .filter(([, value]) => value.trim() && Number(value) !== 1)
        .map(([column, value]) => [column, Number(value)]),
    );
    tables[table] = {
      files,
      rename,
      constants,
      date_formats: dateFormats,
      scale,
      value_maps: {},
    };
  }
  return {
    history_start: draft.history_start,
    as_of: draft.as_of,
    horizon_end: draft.horizon_end,
    max_lead_weeks: Number(draft.max_lead_weeks),
    tables,
  };
}
