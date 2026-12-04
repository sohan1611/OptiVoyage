import { planLabel, usePlanLibrary } from '@/lib/plan-library';
import { Button } from '@/components/ui/button';

export function PlanContextWarning({
  planId,
  recompute,
  action = 'Recompute',
}: {
  planId: string;
  recompute: () => void;
  action?: string;
}) {
  const entry = usePlanLibrary((state) =>
    state.entries.find((item) => item.id === planId),
  );
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-md border border-info/30 bg-info-tint p-3 text-sm text-ink">
      <p role="status" className="min-w-0 wrap-anywhere">
        Results are for {planLabel(planId, entry)} — recompute for the selected
        plan.
      </p>
      <Button variant="outline" size="sm" onClick={recompute}>
        {action}
      </Button>
    </div>
  );
}
