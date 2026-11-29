import type { SolverInfo } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { solverLabel } from '@/lib/solver';

const variants = {
  optimal: 'success',
  feasible: 'info',
  fallback: 'warning',
  heuristic: 'outline',
} as const;

export function SolverBadge({ solver }: { solver: SolverInfo }) {
  return (
    <Badge
      variant={variants[solver.status]}
      aria-label={`Solver status: ${solverLabel(solver)}`}
      className="max-w-full text-left whitespace-normal"
    >
      {solverLabel(solver)}
    </Badge>
  );
}
