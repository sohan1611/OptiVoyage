import { planLabel, usePlanLibrary } from '@/lib/plan-library';

export function SavedPlanSelect({
  value,
  onChange,
  emptyLabel,
}: {
  value?: string;
  onChange: (id: string | undefined) => void;
  emptyLabel: string;
}) {
  const plans = usePlanLibrary((state) => state.entries);
  return (
    <label className="grid min-w-0 gap-2 text-sm font-medium">
      Plan
      <select
        className="h-10 w-full min-w-0 rounded-md border border-input bg-linen px-3"
        value={value ?? ''}
        onChange={(event) => onChange(event.target.value || undefined)}
      >
        <option value="">{emptyLabel}</option>
        {value && !plans.some((plan) => plan.id === value) && (
          <option value={value}>{planLabel(value)}</option>
        )}
        {plans.map((entry) => (
          <option key={entry.id} value={entry.id}>
            {planLabel(entry.id, entry)}
            {entry.id === value ? ' · Active' : ''}
          </option>
        ))}
      </select>
    </label>
  );
}
