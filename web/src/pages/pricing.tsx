import { PlanMetadata } from '@/components/plan/plan-metadata';
import { useAssistantInventory } from '@/components/assistant/inventory-context';
import { SkeletonGrid } from '@/components/ui/skeleton-grid';
import { EmptyState } from '@/components/ui/empty-state';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { eachWeekOfInterval, format, parseISO } from 'date-fns';
import {
  useAnalysisPlans,
  usePricingCurve,
  useTimingAnalysis,
} from '@/api/analysis-hooks';
import { useMeta, useProducts } from '@/api/hooks';
import { PageHeader } from '@/components/layout/page-header';
import { AnalysisState } from '@/components/plan/analysis-state';
import { PriceResponse } from '@/components/pricing/price-response';
import { TimingCard } from '@/components/pricing/timing-card';
import { Card } from '@/components/ui/card';
import { PlanPicker } from '@/components/plan/plan-picker';

export default function Pricing() {
  const source = useAnalysisPlans();
  const catalog = useProducts({ limit: 500 });
  const metadata = useMeta();
  const { product: selectedProduct, week: selectedWeek } = useSearch({
    from: '/app/pricing',
  });
  const navigate = useNavigate({ from: '/app/pricing' });
  const plan = source.plan;
  const largest = plan?.lines.reduce<(typeof plan.lines)[number] | undefined>(
    (best, line) => (!best || line.spend > best.spend ? line : best),
    undefined,
  );
  const catalogProducts = catalog.data?.items ?? [];
  const productsById = new Map<string, { product_id: string; name: string }>(
    catalogProducts.map((item) => [item.product_id, item]),
  );
  for (const line of catalogProducts.length ? (plan?.lines ?? []) : []) {
    if (!productsById.has(line.product_id))
      productsById.set(line.product_id, {
        product_id: line.product_id,
        name: line.product_name,
      });
  }
  const products = [...productsById.values()];
  const product =
    products.find((item) => item.product_id === selectedProduct) ??
    products.find((item) => item.product_id === largest?.product_id) ??
    products[0];
  const dataset = metadata.data?.dataset;
  const weeks = dataset
    ? eachWeekOfInterval(
        {
          start: parseISO(dataset.horizon_start),
          end: parseISO(dataset.horizon_end),
        },
        { weekStartsOn: 1 },
      ).map((date) => format(date, 'yyyy-MM-dd'))
    : [];
  const productLine = plan?.lines
    .filter((line) => line.product_id === product?.product_id)
    .sort((a, b) => b.spend - a.spend)[0];
  const defaultWeek =
    productLine?.travel_week ?? largest?.travel_week ?? weeks[0] ?? '';
  const selectedProductWeek = plan?.lines.some(
    (line) =>
      line.product_id === product?.product_id &&
      line.travel_week === selectedWeek,
  );
  const week =
    selectedWeek && (weeks.includes(selectedWeek) || selectedProductWeek)
      ? selectedWeek
      : defaultWeek;
  const availableWeeks = [
    ...new Set([...weeks, ...(week ? [week] : [])]),
  ].sort();
  const ready = Boolean(
    (plan || source.planCreationBlocked) &&
    catalog.data &&
    metadata.data &&
    product &&
    week,
  );
  const curve = usePricingCurve(
    ready ? product!.product_id : '',
    ready ? week : '',
  );
  const timing = useTimingAnalysis(
    ready ? product!.product_id : '',
    ready ? week : '',
  );
  const sourceError = source.error ?? catalog.error ?? metadata.error;
  useAssistantInventory(
    ready && !sourceError ? product?.product_id : undefined,
    ready && !sourceError ? week : undefined,
    ready && !sourceError ? product?.name : undefined,
  );
  const retry = () => {
    source.retry();
    void catalog.refetch();
    void metadata.refetch();
  };
  const timingAnalysis = timing.data ? (
    <TimingCard timing={timing.data} />
  ) : (
    <AnalysisState
      label="purchase timing"
      error={timing.error}
      retry={() => {
        void timing.refetch();
      }}
    />
  );
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Control / Price with purpose"
        title="Pricing & Timing"
        metadata={<PlanMetadata id={source.id} plan={plan} />}
        description="Choose selling prices and purchase windows that turn pre-bought inventory into margin."
      />
      {sourceError ||
      (!plan && !source.planCreationBlocked) ||
      !catalog.data ||
      !metadata.data ? (
        <AnalysisState
          label="pricing selection"
          error={sourceError}
          retry={retry}
        >
          <div className="space-y-5">
            <SkeletonGrid count={1} className="grid" heightClass="h-44" />
            <SkeletonGrid count={1} className="grid" heightClass="h-[720px]" />
            <SkeletonGrid count={1} className="grid" heightClass="h-[520px]" />
          </div>
        </AnalysisState>
      ) : !products.length || !weeks.length ? (
        <EmptyState
          title="No products or travel weeks available"
          description="Load inventory in the current horizon to explore pricing and purchase timing."
        />
      ) : (
        <>
          <Card appearance="section" className="grid gap-4 md:grid-cols-3">
            <div className="min-w-0">
              <PlanPicker
                plans={source.plans}
                value={plan?.plan_id ?? ''}
                onChange={(plan) => void navigate({ search: { plan } })}
              />
            </div>
            <label className="grid min-w-0 gap-2 text-sm font-medium">
              Product
              <select
                className="h-10 min-w-0 rounded-md border bg-card px-3 focus-visible:outline-2 focus-visible:outline-ring"
                value={product?.product_id ?? ''}
                onChange={(event) =>
                  void navigate({
                    search: {
                      plan: plan?.plan_id,
                      product: event.target.value,
                    },
                  })
                }
              >
                {products.map((item) => (
                  <option key={item.product_id} value={item.product_id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-2 text-sm font-medium">
              Travel week
              <select
                className="h-10 rounded-md border bg-card px-3 focus-visible:outline-2 focus-visible:outline-ring"
                value={week}
                onChange={(event) =>
                  void navigate({
                    search: {
                      plan: plan?.plan_id,
                      product: product?.product_id,
                      week: event.target.value,
                    },
                  })
                }
              >
                {availableWeeks.map((week) => (
                  <option key={week} value={week}>
                    {format(parseISO(week), 'dd MMM yyyy')}
                  </option>
                ))}
              </select>
            </label>
            <p className="text-xs text-subtle md:col-span-2">
              Defaults to the highest-spend line of the selected plan.
            </p>
          </Card>
          {curve.data ? (
            <PriceResponse curve={curve.data} timing={timingAnalysis} />
          ) : (
            <AnalysisState
              label="price response"
              error={curve.error}
              retry={() => {
                void curve.refetch();
              }}
            />
          )}
          {!curve.data && timingAnalysis}
        </>
      )}
    </div>
  );
}
