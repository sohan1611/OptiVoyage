import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Prove / Show the difference"
        title="Proof"
        description="Compare the recommended pre-buy strategy with baselines and show the value of every rupee."
      />
      <EmptyState
        description="Compare the recommended pre-buy strategy with baselines and show the value of every rupee."
        panels={[
          'Strategy backtest against baselines',
          'Profit uplift and capital efficiency',
          'Risk-adjusted performance comparison',
          'Decision audit trail and evidence',
        ]}
      />
    </>
  );
}
