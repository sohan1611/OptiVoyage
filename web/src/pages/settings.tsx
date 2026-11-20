import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Workspace / Make it yours"
        title="Settings"
        description="Set the planning defaults and guardrails for hotel and flight inventory decisions."
      />
      <EmptyState
        description="Set the planning defaults and guardrails for hotel and flight inventory decisions."
        panels={[
          'Default budget and currency',
          'Risk appetite and allocation limits',
          'Planning horizon and as-of date',
          'Workspace preferences',
        ]}
      />
    </>
  );
}
