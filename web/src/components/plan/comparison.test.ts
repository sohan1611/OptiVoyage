import { describe, expect, it } from 'vitest';
import type { PlanLine, PlanResponse } from '@/api/types';
import { meta, mockPlan } from '@/mocks/fixtures';
import { comparePlans, comparisonCsv } from './comparison';

const baseline = mockPlan({ budget: 25_000_000 });
const [unchanged, modified, removed, added] = baseline.lines;
function line(source: PlanLine, quantity: number, spend: number): PlanLine {
  return { ...source, quantity, spend, unit_cost: spend / quantity };
}
function withLines(id: string, lines: PlanLine[]): PlanResponse {
  return {
    ...baseline,
    plan_id: id,
    lines,
    metrics: {
      ...baseline.metrics,
      spend: lines.reduce((sum, item) => sum + item.spend, 0),
    },
  };
}

describe('plan comparison', () => {
  it('matches stable offers across plan-specific line IDs and reconciles add, remove, and quantity changes', () => {
    const a = withLines('a', [
      line(unchanged!, 1, 100.13),
      line(modified!, 1, 25.15),
      line(removed!, 4, 90.24),
    ]);
    const b = withLines('b', [
      { ...line(unchanged!, 1, 100.13), line_id: 'different-unchanged' },
      { ...line(modified!, 2, 50.3), line_id: 'different-quantity' },
      line(added!, 3, 80.59),
    ]);
    const comparison = comparePlans(a, b);
    const diff = comparison.lines;
    expect(diff.changed.map((row) => row.status)).toEqual([
      'Quantity changed',
      'Removed',
      'Added',
    ]);
    expect(diff.changed.map((row) => row.delta)).toEqual([
      25.15, -90.24, 80.59,
    ]);
    expect(diff).toMatchObject({
      unchanged: 100.13,
      unchangedCount: 1,
      totalA: 215.52,
      totalB: 231.02,
      delta: 15.5,
      differenceA: 0,
      differenceB: 0,
    });
    expect(
      diff.changed.reduce((sum, row) => sum + row.aSpend, diff.unchanged),
    ).toBeCloseTo(a.metrics.spend, 2);
    expect(
      diff.changed.reduce((sum, row) => sum + row.bSpend, diff.unchanged),
    ).toBeCloseTo(b.metrics.spend, 2);
    const csv = comparisonCsv(comparison);
    expect(csv.charCodeAt(0)).toBe(0xfeff);
    expect(csv).toContain(
      '"Total line spend","","","","","","",215.52,231.02,15.5',
    );
    expect(csv).toContain('"Plan spend less line spend","","","","","","",0,0');
    expect(csv).not.toContain('₹');
  });

  it('includes shortlist, exclusions and lock quantities in the settings diff and CSV', () => {
    const a = mockPlan({ budget: 25_000_000 });
    const b = {
      ...a,
      request: {
        ...a.request,
        include_offer_ids: ['offer-a', 'offer-b'],
        exclude_offer_ids: ['offer-b'],
        locked_quantities: { 'offer-a': 8 },
      },
    };
    const comparison = comparePlans(a, b);
    expect(
      comparison.settings.filter(({ label }) =>
        ['Shortlist', 'Excluded offers', 'Quantity locks'].includes(label),
      ),
    ).toEqual([
      { label: 'Shortlist', a: 'All', b: '2 offers · offer-a, offer-b' },
      { label: 'Excluded offers', a: 'None', b: 'offer-b' },
      { label: 'Quantity locks', a: 'None', b: 'offer-a · 8 units' },
    ]);
    expect(comparisonCsv(comparison)).toContain(
      '"Quantity locks","None","offer-a · 8 units","Different"',
    );
  });

  it('compares tail risk only for two exact solutions and warns about differing assumptions', () => {
    const a = mockPlan({ budget: 25_000_000, mode: 'exact' });
    const b = mockPlan({ budget: 50_000_000, mode: 'exact' });
    a.metrics.cvar_95 = 100;
    b.metrics.cvar_95 = 200;
    a.metrics.prob_loss = 0.25;
    b.metrics.prob_loss = 0.5;
    const exact = comparePlans(a, b, meta.dataset, {
      ...meta.dataset,
      config_hash: 'different',
      as_of: '2026-11-21',
    });
    expect(exact.warnings).toEqual([
      'These plans use different datasets.',
      'These plans use different as-of dates.',
    ]);
    expect(
      exact.metrics.find((row) => row.label === 'Tail loss (CVaR₉₅)'),
    ).toMatchObject({ a: 100, b: 200, delta: 100 });
    expect(
      exact.metrics.find((row) => row.label === 'Probability of loss'),
    ).toMatchObject({ delta: 0.25 });
    expect(
      exact.destinations.reduce((sum, row) => sum + (row.delta ?? 0), 0),
    ).toBeCloseTo(b.metrics.spend - a.metrics.spend, 2);
    expect(
      exact.kinds.reduce((sum, row) => sum + (row.delta ?? 0), 0),
    ).toBeCloseTo(b.metrics.spend - a.metrics.spend, 2);
    b.solver = { ...b.solver, actual: 'greedy_lagrangian', status: 'fallback' };
    expect(
      comparePlans(a, b, meta.dataset, meta.dataset).metrics.map(
        (row) => row.label,
      ),
    ).not.toContain('Probability of loss');
    const fast = comparePlans(a, baseline);
    expect(fast.warnings).toEqual([
      'Dataset and as-of comparability could not be verified for these plans.',
      'These plans use different planning modes.',
    ]);
  });
});
