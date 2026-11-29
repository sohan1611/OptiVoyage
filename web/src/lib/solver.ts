import type { PlanResponse, SolverInfo } from '@/api/types';
import { formatNumber, formatPct } from './format';

const solverNames: Record<SolverInfo['actual'], string> = {
  greedy_lagrangian: 'fast heuristic',
  milp_cvar: 'exact solver',
};

/** Describes how a plan was solved; "Optimal" appears only when the solver certified it. */
export function solverLabel(solver: SolverInfo): string {
  switch (solver.status) {
    case 'optimal':
      return 'Optimal';
    case 'feasible': {
      const parts = ['Feasible'];
      if (solver.gap != null) parts.push(`gap ${formatPct(solver.gap, 2)}`);
      if (solver.time_limit_s != null)
        parts.push(`time limit ${formatNumber(solver.time_limit_s)} s`);
      return parts.join(' · ');
    }
    case 'fallback':
      return (
        `Fallback to ${solverNames[solver.actual]}` +
        (solver.fallback_reason ? `: ${solver.fallback_reason}` : '')
      );
    case 'heuristic':
      return 'Fast heuristic';
  }
}

const emptyReasons: Record<
  NonNullable<PlanResponse['empty_reason']>,
  string
> = {
  budget_below_cheapest_lot:
    'The budget is below the cost of the cheapest purchasable lot. Raise the budget.',
  no_open_offers:
    'No supplier offers are open for the selected destinations, kinds and travel weeks.',
  caps_exclude_everything:
    'The destination or supplier share caps exclude every offer. Loosen the caps.',
  no_allocation_selected:
    'No purchase improves risk-adjusted profit at this risk setting. Lower the risk aversion or widen the filters.',
  legacy_empty_plan: 'This saved plan recommends no purchases.',
};

/** Explains a feasible plan that recommends no purchases, using the server's reason code. */
export function emptyPlanText(
  reason: NonNullable<PlanResponse['empty_reason']>,
) {
  return emptyReasons[reason];
}
