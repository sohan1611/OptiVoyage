import { PlanMetadata } from '@/components/plan/plan-metadata';
import { EmptyState } from '@/components/ui/empty-state';
import { useAnalysisPlans } from '@/api/analysis-hooks';
import { PageHeader } from '@/components/layout/page-header';
import { AnalysisState } from '@/components/plan/analysis-state';
import { PlanPicker } from '@/components/plan/plan-picker';
import { RiskSimulation } from '@/components/risk/simulation';

export default function Risk() {
  const source = useAnalysisPlans();
  const plan = source.plan;
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Control / Protect the downside"
        title="Risk Lab"
        metadata={<PlanMetadata id={source.id} plan={plan} />}
        description="Stress-test pre-buy commitments against weak demand, price shocks and unsold inventory."
      />
      <div className="max-w-md">
        <PlanPicker
          plans={source.plans}
          value={plan?.plan_id ?? ''}
          onChange={source.select}
        />
      </div>
      {!plan && source.planCreationBlocked ? (
        <EmptyState
          title="Select a plan to review risk"
          description={
            source.planCreationBlocked +
            ' Open a saved plan from the page switcher.'
          }
        />
      ) : !plan ? (
        <AnalysisState label="plan" error={source.error} retry={source.retry} />
      ) : plan.lines.length ? (
        <RiskSimulation plan={plan} />
      ) : (
        <EmptyState
          title="No inventory to simulate"
          description="Choose another plan, or broaden the allocation in Optimizer Studio."
        />
      )}
    </div>
  );
}
