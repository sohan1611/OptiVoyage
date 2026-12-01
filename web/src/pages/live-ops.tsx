import { useEffect } from 'react';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { useAnalysisPlans } from '@/api/analysis-hooks';
import { useSimSession } from '@/api/operations-hooks';
import { usePlan } from '@/api/hooks';
import { useMissingPlan } from '@/api/planning-store';
import { PageHeader } from '@/components/layout/page-header';
import { LiveSession } from '@/components/live-ops/session';
import { PlanPicker } from '@/components/plan/plan-picker';
import { PlanContextWarning } from '@/components/plan/plan-context-warning';
import { QueryState } from '@/components/ui/query-state';
import { EmptyState } from '@/components/ui/empty-state';
import { Button } from '@/components/ui/button';

export default function LiveOps() {
  const { session: sessionId = '' } = useSearch({ from: '/app/live-ops' });
  const navigate = useNavigate({ from: '/app/live-ops' });
  const setSession = (session?: string) =>
    void navigate({
      search: (search) => ({ ...search, session }),
      replace: true,
    });
  const restored = useSimSession(sessionId);
  const source = useAnalysisPlans(!sessionId);
  const sessionPlanId = restored.data?.plan_id;
  const sessionPlan = usePlan(sessionPlanId);
  const sessionPlanMissing = useMissingPlan(sessionPlanId, sessionPlan.error);
  const { select, id, plan } = source;
  useEffect(() => {
    if (sessionPlanMissing) {
      void navigate({
        search: (search) =>
          search.session === sessionId
            ? {
                ...search,
                session: undefined,
                plan: search.plan === sessionPlanId ? undefined : search.plan,
              }
            : search,
        replace: true,
      });
    } else if (!id && sessionPlanId) select(sessionPlanId, true);
  }, [id, navigate, sessionId, sessionPlanId, sessionPlanMissing, select]);
  const mismatch = Boolean(
    !sessionPlanMissing && id && sessionPlanId && id !== sessionPlanId,
  );
  const restoring = Boolean(sessionId && !restored.data);
  const plans = source.plans;

  const planPicker = (
    <PlanPicker
      plans={plans}
      value={(source.missing ? undefined : id) ?? plan?.plan_id ?? ''}
      onChange={(value) =>
        void navigate({ search: { plan: value, session: undefined } })
      }
    />
  );
  const ready =
    !mismatch &&
    !restoring &&
    !sessionPlanMissing &&
    plan &&
    (!sessionId || id) &&
    plan.lines.length > 0;
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Control / Stay on course"
        title="Live Ops"
        description="Simulated market — track pickup, act on inventory alerts and compare profit with the untouched plan."
      />
      {!ready && planPicker}
      {mismatch && sessionPlanId ? (
        <PlanContextWarning
          planId={sessionPlanId}
          recompute={() => setSession()}
          action="Choose a new session"
        />
      ) : !sessionId && !plan && source.planCreationBlocked ? (
        <EmptyState
          title="Select a plan to view Live Ops"
          description={
            source.planCreationBlocked +
            ' Open a saved plan from the page switcher.'
          }
        />
      ) : sessionPlanMissing || restoring || !plan || (sessionId && !id) ? (
        <div className="space-y-3">
          <QueryState
            label={sessionId ? 'saved session' : 'plan'}
            error={restored.error ?? (restoring ? null : source.error)}
            retry={restoring ? () => void restored.refetch() : source.retry}
          />
          {sessionId && (restored.error || source.error) && (
            <Button variant="outline" onClick={() => setSession()}>
              Choose a plan
            </Button>
          )}
        </div>
      ) : plan.lines.length ? (
        <LiveSession
          key={plan.plan_id}
          plan={plan}
          planPicker={planPicker}
          sessionId={sessionId}
          onSession={setSession}
        />
      ) : (
        <EmptyState
          title="No inventory to operate"
          description="Choose another plan, or broaden the allocation in Optimizer Studio."
        />
      )}
    </div>
  );
}
