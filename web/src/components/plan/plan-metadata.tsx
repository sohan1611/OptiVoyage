import { useId, useState } from 'react';
import type { PlanResponse } from '@/api/types';
import { labelPlan, planLabel, usePlanLibrary } from '@/lib/plan-library';
import { deadlineDate } from '@/lib/order-deadline';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

export function PlanRename({ id, name }: { id: string; name?: string }) {
  const inputId = useId();
  return (
    <form
      key={name}
      className="flex flex-wrap items-center gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        const label = new FormData(event.currentTarget).get('label');
        if (typeof label === 'string') labelPlan(id, label);
      }}
    >
      <label htmlFor={inputId} className="min-w-0">
        <span className="sr-only">Plan name</span>
        <Input
          id={inputId}
          name="label"
          defaultValue={name}
          placeholder="Plan name"
          maxLength={80}
        />
      </label>
      <Button type="submit" size="sm" variant="outline">
        Save name
      </Button>
    </form>
  );
}

export function PlanMetadata({
  id,
  plan,
  active = true,
  editable = false,
  context,
}: {
  id?: string;
  plan?: PlanResponse;
  active?: boolean;
  editable?: boolean;
  context?: string;
}) {
  const planId = plan?.plan_id ?? id;
  const entry = usePlanLibrary((state) =>
    state.entries.find((item) => item.id === planId),
  );
  const [copy, setCopy] = useState<{ id: string; complete: boolean }>();
  if (!planId) return null;
  const date = plan ? plan.as_of : entry?.summary?.as_of;
  return (
    <div
      role="group"
      aria-label={context ?? 'Plan context'}
      className="mt-2 space-y-2 text-sm"
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {active && <Badge variant="outline">Active</Badge>}
        <span className="font-medium wrap-anywhere">
          {planLabel(planId, entry, plan)}
        </span>
        {date ? (
          <time className="text-xs text-subtle" dateTime={date}>
            As of {deadlineDate(date)}
          </time>
        ) : (
          <span className="text-xs text-subtle">Plan date unavailable</span>
        )}
      </div>
      {editable && plan && (
        <div className="flex flex-wrap items-start gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              void Promise.resolve()
                .then(() => navigator.clipboard.writeText(planId))
                .then(
                  () => setCopy({ id: planId, complete: true }),
                  () => setCopy({ id: planId, complete: false }),
                );
            }}
          >
            Copy plan ID
          </Button>
          <details className="max-w-full space-y-2">
            <summary className="cursor-pointer py-1.5 font-medium text-info">
              Rename plan
            </summary>
            <PlanRename id={planId} name={entry?.label} />
          </details>
          {copy?.id === planId && (
            <p role="status" className="text-xs text-subtle">
              {copy.complete ? (
                'Plan ID copied.'
              ) : (
                <>
                  Copy this plan ID{' '}
                  <code className="wrap-anywhere">{planId}</code>
                </>
              )}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
