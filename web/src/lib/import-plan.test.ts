import { describe, expect, it } from 'vitest';
import type { ImportFilePreview } from '@/api/types';
import { importSchema } from '@/mocks/import-fixtures';
import {
  assignFile,
  buildPlan,
  draftFromPreview,
  draftProblems,
  humanize,
  updateTable,
} from './import-plan';

const file = (
  name: string,
  columns: string[],
  table: string | null,
): ImportFilePreview => ({
  file: name,
  rows: 10,
  columns: columns.map((column) => ({ name: column, samples: [] })),
  suggested_table: table,
  suggested_rename: {},
});

const bookings = file(
  'export.csv',
  ['Product ID', 'booking_week', 'Stay Week', 'Units', 'avg_price', 'channel'],
  'bookings',
);

describe('import plan', () => {
  it('labels tables in business language', () => {
    expect(humanize('rate_quotes')).toBe('Rate quotes');
    expect(humanize('fx_rates')).toBe('FX rates');
  });

  it('starts from the template clock and maps columns by normalized name', () => {
    const draft = draftFromPreview(importSchema, [bookings]);
    expect(draft.as_of).toBe(importSchema.template_plan.as_of);
    expect(draft.assignments).toEqual({ 'export.csv': 'bookings' });
    expect(draft.tables.bookings?.columns).toMatchObject({
      product_id: { source: 'Product ID' },
      stay_week: { source: 'Stay Week' },
      units: { source: 'Units' },
    });
    const plan = buildPlan(draft);
    expect(plan.tables.bookings).toMatchObject({
      files: ['export.csv'],
      rename: { 'Product ID': 'product_id', Units: 'units' },
      constants: {},
      scale: {},
    });
  });

  it('keeps manual choices when files move and builds constants, formats and scale', () => {
    let draft = draftFromPreview(importSchema, [bookings]);
    draft = updateTable(draft, 'bookings', (table) => ({
      columns: { ...table.columns, avg_price: { constant: ' 4500 ' } },
      dateFormats: { booking_week: '%d/%m/%Y', stay_week: ' ' },
      scales: { units: '1', avg_price: '0.01' },
    }));
    const extra = file('second.csv', ['product_id', 'units'], null);
    draft = assignFile(
      draft,
      importSchema,
      [bookings, extra],
      'second.csv',
      'bookings',
    );
    expect(draft.tables.bookings?.columns.avg_price).toEqual({
      constant: ' 4500 ',
    });
    const plan = buildPlan(draft).tables.bookings;
    expect(plan?.files).toEqual(['export.csv', 'second.csv']);
    expect(plan?.constants).toEqual({ avg_price: '4500' });
    expect(plan?.date_formats).toEqual({ booking_week: '%d/%m/%Y' });
    expect(plan?.scale).toEqual({ avg_price: 0.01 });
    draft = assignFile(
      draft,
      importSchema,
      [bookings, extra],
      'export.csv',
      '',
    );
    draft = assignFile(
      draft,
      importSchema,
      [bookings, extra],
      'second.csv',
      '',
    );
    expect(draft.tables.bookings).toBeUndefined();
  });

  it('lists what blocks a dry run', () => {
    let draft = draftFromPreview(importSchema, [bookings]);
    draft = updateTable(draft, 'bookings', (table) => ({
      ...table,
      columns: {
        ...table.columns,
        booking_week: { source: 'Units' },
        avg_price: { none: true },
      },
      scales: { units: '-2' },
    }));
    draft = {
      ...draft,
      horizon_end: draft.history_start,
      max_lead_weeks: '1.5',
    };
    const problems = draftProblems(draft, importSchema);
    expect(problems).toEqual(
      expect.arrayContaining([
        'Dates must run history start → as-of date → horizon end.',
        'Longest booking lead must be a whole number of weeks.',
        'Assign a file to Rate quotes (required).',
        'Bookings: choose a source column or constant for avg_price.',
        'Bookings: “Units” is mapped to both booking_week and units.',
        'Bookings: scale for units must be positive.',
      ]),
    );
    expect(problems).not.toContain('Assign a file to FX rates (required).');
  });
});
