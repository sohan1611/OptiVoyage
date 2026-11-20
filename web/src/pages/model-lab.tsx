import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Understand / Know the signal"
        title="Model Lab"
        description="Inspect the forecasts behind each inventory decision and understand what drives them."
      />
      <EmptyState
        description="Inspect the forecasts behind each inventory decision and understand what drives them."
        panels={[
          'Forecast accuracy by horizon',
          'Model comparison and backtests',
          'Feature contributions and explanations',
          'Data quality and drift diagnostics',
        ]}
      />
    </>
  );
}
