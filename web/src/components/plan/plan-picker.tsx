import { formatNumber } from '@/lib/format';
import { Link } from '@tanstack/react-router';
import { planLabel, usePlanLibrary } from '@/lib/plan-library';
import { temporaryStorage } from '@/lib/provenance';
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
  const entries = new Map(saved.map((entry) => [entry.id, entry]));
  const request = plans.find((plan) => plan.plan_id === value)?.request;
  const locks = Object.values(request?.locked_quantities ?? {}).filter(
    (units) => units > 0,
  ).length;
  const fit = [
    request?.include_offer_ids != null &&
      'Shortlist ' + formatNumber(request.include_offer_ids.length),
    Boolean(request?.exclude_offer_ids?.length) &&
      'Exclusions ' + formatNumber(request?.exclude_offer_ids?.length ?? 0),
    locks > 0 && 'Locks ' + formatNumber(locks),
  ]
    .filter(Boolean)
    .join(' · ');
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
              <option value={value}>
                {planLabel(value, entries.get(value))} · Active
              </option>
            )}
          {plans.map((plan) => (
            <option key={plan.plan_id} value={plan.plan_id}>
              {planLabel(plan.plan_id, entries.get(plan.plan_id), plan)}
              {plan.plan_id === value ? ' · Active' : ''}
            </option>
          ))}
        </select>
      </label>
      {fit && <p className="text-xs text-subtle">{fit}</p>}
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
