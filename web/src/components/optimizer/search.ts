import { MIN_BUDGET, MAX_BUDGET } from './budget';
import type { PlanRequest } from '@/api/types';

/** Reads optional optimizer controls from navigation, ignoring invalid or unbounded values. */
export function optimizerSearch(search: string): Partial<PlanRequest> {
  const params = new URLSearchParams(search);
  const result: Partial<PlanRequest> = {};
  const budget = Number(params.get('budget'));
  const risk = Number(params.get('risk_aversion'));
  if (
    params.has('budget') &&
    Number.isFinite(budget) &&
    budget >= MIN_BUDGET &&
    budget <= MAX_BUDGET
  )
    result.budget = budget;
  if (params.get('risk_aversion')?.trim() && Number.isFinite(risk) && risk >= 0)
    result.risk_aversion = risk;
  return result;
}
