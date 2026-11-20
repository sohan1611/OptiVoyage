import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Plan / Find the edge"
        title="Opportunities"
        description="Find hotel and flight inventory worth pre-buying before the market catches up."
      />
      <EmptyState
        description="Find hotel and flight inventory worth pre-buying before the market catches up."
        panels={[
          'Destination opportunity ranking',
          'Hotel and flight supply signals',
          'Expected margin and sell-through',
          'Seasonal and event catalysts',
        ]}
      />
    </>
  );
}
