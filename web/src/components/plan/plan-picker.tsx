import { Link } from '@tanstack/react-router';
import { usePlanLibrary } from '@/lib/plan-library';
import { solverLabel } from '@/lib/solver';
import { temporaryStorage } from '@/lib/provenance';
import { formatINRWithExact, formatNumber } from '@/lib/format';
import type { PlanResponse } from '@/api/types';

export function PlanPicker({
  plans,
  value,
  onChange,
}: {
  plans: PlanResponse[];
  value: string;
  onChange: (id: string) => void;
}) {
  const saved = usePlanLibrary((state) => state.entries);
  const labels = new Map(saved.map((entry) => [entry.id, entry.label]));
  return (
    <div className="space-y-2">
      <label className="grid min-w-0 gap-2 text-sm font-medium">
        Plan
        <select
          className="h-10 min-w-0 rounded-md border bg-card px-3 text-sm focus-visible:outline-2 focus-visible:outline-ring"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          disabled={!plans.length}
        >
          {!plans.length && (
            <option value={value}>No plans available yet</option>
          )}
          {plans.length > 0 &&
            value &&
            !plans.some((plan) => plan.plan_id === value) && (
              <option value={value}>Selected plan · {value}</option>
            )}
          {plans.map((plan, index) => (
            <option key={plan.plan_id} value={plan.plan_id}>
              {labels.get(plan.plan_id)
                ? `${labels.get(plan.plan_id)} · `
                : index === 0
                  ? 'Latest · '
                  : ''}
              {plan.request.mode === 'exact' ? 'Exact' : 'Fast'} ·{' '}
              {formatINRWithExact(plan.metrics.budget)} ·{' '}
              {solverLabel(plan.solver)} ·{' '}
              {plan.request.include_offer_ids != null
                ? `Shortlist ${formatNumber(plan.request.include_offer_ids.length)} · `
                : ''}
              {plan.request.exclude_offer_ids?.length
                ? `Exclusions ${formatNumber(plan.request.exclude_offer_ids.length)} · `
                : ''}
              {Object.values(plan.request.locked_quantities ?? {}).some(
                (units) => units > 0,
              )
                ? `Locks ${formatNumber(Object.values(plan.request.locked_quantities ?? {}).filter((units) => units > 0).length)} · `
                : ''}
              {plan.plan_id}
            </option>
          ))}
        </select>
      </label>
      <Link
        to="/app/compare"
        search={{ a: value || undefined }}
        className="inline-block text-sm text-info underline underline-offset-4"
      >
        Compare
      </Link>
      {plans.length > 0 && (
        <p className="text-xs text-subtle">{temporaryStorage}</p>
      )}
    </div>
  );
}
