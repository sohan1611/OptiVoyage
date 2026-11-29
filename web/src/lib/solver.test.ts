import { describe, expect, it } from 'vitest';
import type { SolverInfo } from '@/api/types';
import { emptyPlanText, solverLabel } from './solver';

const base: SolverInfo = {
  requested: 'exact',
  actual: 'milp_cvar',
  status: 'optimal',
  gap: null,
  time_limit_s: null,
  fallback_reason: null,
};

describe('solverLabel', () => {
  it('claims optimality only for a certified optimal status', () => {
    expect(solverLabel(base)).toBe('Optimal');
    for (const status of ['feasible', 'fallback', 'heuristic'] as const)
      expect(solverLabel({ ...base, status })).not.toMatch(/optimal/i);
  });

  it('describes gap, time limit, fallback reason and the fast heuristic', () => {
    expect(
      solverLabel({
        ...base,
        status: 'feasible',
        gap: 0.0123,
        time_limit_s: 20,
      }),
    ).toBe('Feasible · gap 1.23% · time limit 20 s');
    expect(
      solverLabel({
        ...base,
        status: 'fallback',
        actual: 'greedy_lagrangian',
        fallback_reason: 'solver timed out',
      }),
    ).toBe('Fallback to fast heuristic: solver timed out');
    expect(
      solverLabel({
        ...base,
        requested: 'fast',
        actual: 'greedy_lagrangian',
        status: 'heuristic',
      }),
    ).toBe('Fast heuristic');
  });

  it('explains every empty-plan reason in plain language', () => {
    for (const reason of [
      'budget_below_cheapest_lot',
      'no_open_offers',
      'caps_exclude_everything',
      'no_allocation_selected',
      'legacy_empty_plan',
    ] as const)
      expect(emptyPlanText(reason)).toMatch(/^[A-Z].+\.$/);
  });
});
