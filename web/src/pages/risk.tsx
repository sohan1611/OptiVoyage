import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Control / Protect the downside"
        title="Risk Lab"
        description="Stress-test pre-buy commitments against weak demand, price shocks and unsold inventory."
      />
      <EmptyState
        description="Stress-test pre-buy commitments against weak demand, price shocks and unsold inventory."
        panels={[
          'Profit distribution and CVaR',
          'Demand and price stress scenarios',
          'Concentration and exposure limits',
          'Downside loss by inventory cohort',
        ]}
      />
    </>
  );
}
