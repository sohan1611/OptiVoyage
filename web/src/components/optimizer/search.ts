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
    budget > 0 &&
    budget <= 10_000_000_000
  )
    result.budget = budget;
  if (params.get('risk_aversion')?.trim() && Number.isFinite(risk) && risk >= 0)
    result.risk_aversion = risk;
  return result;
}
