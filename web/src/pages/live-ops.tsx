import { useState } from 'react';
import { useAnalysisPlans } from '@/api/analysis-hooks';
import { PageHeader } from '@/components/layout/page-header';
import { LiveSession } from '@/components/live-ops/session';
import { PlanPicker } from '@/components/plan/plan-picker';
import { QueryState } from '@/components/ui/query-state';
import { EmptyState } from '@/components/ui/empty-state';
import { Card } from '@/components/ui/card';

export default function LiveOps() {
  const source = useAnalysisPlans();
  const [selected, setSelected] = useState('');
  const plan =
    source.plans.find((item) => item.plan_id === selected) ?? source.plans[0];
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Control / Stay on course"
        title="Live Ops"
        description="Simulated market — track pickup, act on inventory alerts and compare profit with the static plan."
      />
      <Card className="p-5">
        <PlanPicker
          plans={source.plans}
          value={plan?.plan_id ?? ''}
          onChange={setSelected}
        />
      </Card>
      {!plan ? (
        <QueryState label="plan" error={source.error} retry={source.retry} />
      ) : plan.lines.length ? (
        <LiveSession key={plan.plan_id} plan={plan} />
      ) : (
        <EmptyState
          title="No inventory to operate"
          description="Choose another plan, or broaden the allocation in Optimizer Studio."
        />
      )}
    </div>
  );
}
