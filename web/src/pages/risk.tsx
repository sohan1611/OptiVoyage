import { useState } from 'react';
import { useAnalysisPlans } from '@/api/analysis-hooks';
import { PageHeader } from '@/components/layout/page-header';
import { AnalysisState } from '@/components/plan/analysis-state';
import { PlanPicker } from '@/components/plan/plan-picker';
import { RiskSimulation } from '@/components/risk/simulation';
import { Card } from '@/components/ui/card';

export default function Risk() {
  const source = useAnalysisPlans();
  const [selected, setSelected] = useState('');
  const plan =
    source.plans.find((plan) => plan.plan_id === selected) ?? source.plans[0];
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Control / Protect the downside"
        title="Risk Lab"
        description="Stress-test pre-buy commitments against weak demand, price shocks and unsold inventory."
      />
      <Card className="p-5">
        <PlanPicker
          plans={source.plans}
          value={plan?.plan_id ?? ''}
          onChange={setSelected}
        />
      </Card>
      {!plan ? (
        <AnalysisState label="plan" error={source.error} retry={source.retry} />
      ) : plan.lines.length ? (
        <RiskSimulation key={plan.plan_id} plan={plan} />
      ) : (
        <Card className="p-6">
          <h2 className="font-semibold">No inventory to simulate</h2>
          <p className="mt-2 text-sm text-subtle">
            Choose another plan, or broaden the allocation in Optimizer Studio.
          </p>
        </Card>
      )}
    </div>
  );
}
