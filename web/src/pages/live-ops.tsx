import { useState } from 'react';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { useAnalysisPlans } from '@/api/analysis-hooks';
import { usePlan } from '@/api/hooks';
import { useSimSession } from '@/api/operations-hooks';
import { PageHeader } from '@/components/layout/page-header';
import { LiveSession } from '@/components/live-ops/session';
import { PlanPicker } from '@/components/plan/plan-picker';
import { QueryState } from '@/components/ui/query-state';
import { EmptyState } from '@/components/ui/empty-state';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';

export default function LiveOps() {
  const { session: sessionId = '' } = useSearch({ from: '/app/live-ops' });
  const navigate = useNavigate({ from: '/app/live-ops' });
  const setSession = (session?: string) =>
    void navigate({ search: { session }, replace: true });
  const restored = useSimSession(sessionId);
  const savedPlan = usePlan(restored.data?.plan_id);
  const source = useAnalysisPlans(!sessionId);
  const [selected, setSelected] = useState('');
  const plan = sessionId
    ? savedPlan.data
    : (source.plans.find((item) => item.plan_id === selected) ??
      source.plans[0]);
  const plans =
    plan && !source.plans.some((item) => item.plan_id === plan.plan_id)
      ? [plan, ...source.plans]
      : source.plans;
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Control / Stay on course"
        title="Live Ops"
        description="Simulated market — track pickup, act on inventory alerts and compare profit with the untouched plan."
      />
      <Card className="p-5">
        <PlanPicker
          plans={plans}
          value={plan?.plan_id ?? ''}
          onChange={(value) => {
            setSelected(value);
            setSession();
          }}
        />
      </Card>
      {sessionId && (restored.error || savedPlan.error) ? (
        <div className="space-y-3">
          <QueryState
            label="saved session"
            error={restored.error ?? savedPlan.error}
            retry={() => {
              if (restored.error) void restored.refetch();
              else void savedPlan.refetch();
            }}
          />
          <Button variant="outline" onClick={() => setSession()}>
            Choose a plan
          </Button>
        </div>
      ) : !plan ? (
        <QueryState
          label={sessionId ? 'saved session' : 'plan'}
          error={source.error}
          retry={source.retry}
        />
      ) : plan.lines.length ? (
        <LiveSession
          key={plan.plan_id}
          plan={plan}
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
