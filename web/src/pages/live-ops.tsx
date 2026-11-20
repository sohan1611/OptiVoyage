import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Control / Stay on course"
        title="Live Ops"
        description="Track pre-bought inventory as it sells and spot commitments that need attention."
      />
      <EmptyState
        description="Track pre-bought inventory as it sells and spot commitments that need attention."
        panels={[
          'Committed inventory and sales progress',
          'Budget utilization and realized margin',
          'Expiry and unsold inventory alerts',
          'Recommended operational actions',
        ]}
      />
    </>
  );
}
