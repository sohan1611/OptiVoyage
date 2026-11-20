import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Understand / Read the market"
        title="Demand Explorer"
        description="See when and where room-nights and flight seats are likely to sell."
      />
      <EmptyState
        description="See when and where room-nights and flight seats are likely to sell."
        panels={[
          'Demand forecast and uncertainty bands',
          'Destination and departure-date filters',
          'Seasonality and event uplift',
          'Hotel and flight demand comparison',
        ]}
      />
    </>
  );
}
