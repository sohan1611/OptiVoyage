import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
export default function Page() {
  return (
    <>
      <PageHeader
        eyebrow="Control / Price with purpose"
        title="Pricing & Timing"
        description="Choose selling prices and release windows that turn pre-bought inventory into margin."
      />
      <EmptyState
        description="Choose selling prices and release windows that turn pre-bought inventory into margin."
        panels={[
          'Recommended selling prices',
          'Price elasticity and margin curves',
          'Release timing by stay or departure date',
          'Markdown and sell-through scenarios',
        ]}
      />
    </>
  );
}
