import { MIN_BUDGET, MAX_BUDGET } from './budget';

type OptimizerSearch = {
  budget?: number;
  risk_aversion?: number;
  include_offer_ids?: string[];
};

function numberParam(value: unknown) {
  if (typeof value === 'number') return value;
  return typeof value === 'string' && value.trim() ? Number(value) : Number.NaN;
}

/** Reads optional optimizer controls from navigation, keeping offer IDs intact. */
export function optimizerSearch(
  search: Record<string, unknown>,
): OptimizerSearch {
  const result: OptimizerSearch = {};
  const budget = numberParam(search.budget);
  const risk = numberParam(search.risk_aversion);
  if (Number.isFinite(budget) && budget >= MIN_BUDGET && budget <= MAX_BUDGET)
    result.budget = budget;
  if (Number.isFinite(risk) && risk >= 0) result.risk_aversion = risk;
  const shortlist = search.include_offer_ids;
  if (
    Array.isArray(shortlist) &&
    shortlist.every(
      (id): id is string => typeof id === 'string' && Boolean(id.trim()),
    )
  )
    result.include_offer_ids = [...new Set(shortlist)];
  return result;
}
