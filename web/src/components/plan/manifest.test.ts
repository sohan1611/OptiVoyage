import { describe, expect, it } from 'vitest';
import { mockPlan, meta } from '@/mocks/fixtures';
import { buildManifest } from './manifest';
import { encodeCsv } from '@/lib/csv';

describe('purchase manifest', () => {
  it('groups interleaved suppliers and reconciles quantities and INR totals', () => {
    const base = mockPlan({ budget: 50_000_000 });
    const source = base.lines[0]!;
    const plan = {
      ...base,
      metrics: { ...base.metrics, spend: 8.83 },
      lines: [
        {
          ...source,
          supplier_id: 'b',
          supplier_name: '@B',
          offer_id: 'b1',
          quantity: 3,
          unit_cost: 0.11,
          spend: 0.33,
        },
        {
          ...source,
          supplier_id: 'a',
          supplier_name: 'A',
          offer_id: 'a1',
          quantity: 3,
          unit_cost: 2.5,
          spend: 7.5,
        },
        {
          ...source,
          supplier_id: 'b',
          supplier_name: '@B',
          offer_id: 'b2',
          quantity: 1,
          unit_cost: 1,
          spend: 1,
        },
      ],
    };
    const [draft, provenance, , headers, ...rows] = buildManifest(plan, meta)
      .slice(1)
      .split('\r\n');
    expect(draft).toBe('"DRAFT — simulated plan, not a purchase order"');
    expect(provenance).toContain('Simulated data · small · as of 20 Nov 2026');
    expect(headers).toContain(
      '"Quote expiry Monday","Order by","Deadline status"',
    );
    expect(rows[0]).toContain(
      '"' + source.buy_by + '","' + source.order_deadline + '","Upcoming"',
    );
    const fields = rows.map((row) => row.split(','));
    expect(fields.map((row) => row[0])).toEqual([
      '"Buy line"',
      '"Supplier subtotal"',
      '"Buy line"',
      '"Buy line"',
      '"Supplier subtotal"',
      '"Plan spend reconciliation"',
    ]);
    expect(fields[2]?.[1]).toBe('"\'@B"');
    expect(rows[2]).toContain('"not modeled"');
    for (const row of fields.filter((row) => row[0] === '"Buy line"'))
      expect(Number(row[7]) * Number(row[8])).toBeCloseTo(Number(row[9]));
    const supplierTotals = fields
      .filter((row) => row[0] === '"Supplier subtotal"')
      .map((row) => Number(row[9]));
    expect(supplierTotals).toEqual([7.5, 1.33]);
    expect(supplierTotals.reduce((sum, spend) => sum + spend)).toBeCloseTo(
      plan.metrics.spend,
    );
    expect(Number(fields.at(-1)?.[9])).toBe(plan.metrics.spend);
    expect(rows.at(-1)).toContain('"Reconciled"');
  });
});

describe('CSV encoding', () => {
  it.each(['=foo', '+foo', '-foo', '@foo', '\tfoo', '\rfoo'])(
    'neutralizes %j while leaving negative numbers raw',
    (value) => {
      expect(encodeCsv([[value, -123, 0, 1.25]])).toBe(
        `\uFEFF"'${value}",-123,0,1.25`,
      );
    },
  );
});
