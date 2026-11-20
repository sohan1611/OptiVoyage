import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Plan / Put capital to work"
        title="Optimizer Studio"
        description="Allocate the budget across hotels and flights to maximize risk-adjusted profit."
      />
      <EmptyState
        description="Allocate the budget across hotels and flights to maximize risk-adjusted profit."
        panels={[
          'Budget and risk appetite controls',
          'Recommended pre-buy allocation',
          'Inventory quantities and entry costs',
          'Expected profit and CVaR trade-off',
        ]}
      />
    </>
  );
}
