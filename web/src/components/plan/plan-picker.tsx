import { formatINR } from '@/lib/format';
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
  return (
    <label className="grid min-w-0 gap-2 text-sm font-medium">
      Plan
      <select
        className="h-10 min-w-0 rounded-md border bg-card px-3 text-sm focus-visible:outline-2 focus-visible:outline-ring"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={!plans.length}
      >
        {!plans.length && (
          <option value="">Preparing current-budget plan…</option>
        )}
        {plans.map((plan, index) => (
          <option key={plan.plan_id} value={plan.plan_id}>
            {index === 0 ? 'Latest · ' : ''}
            {plan.request.mode === 'exact' ? 'Exact' : 'Fast'} ·{' '}
            {formatINR(plan.metrics.budget)} · {plan.plan_id}
          </option>
        ))}
      </select>
    </label>
  );
}
