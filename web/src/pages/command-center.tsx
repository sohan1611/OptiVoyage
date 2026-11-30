import { PrintPlan } from '@/components/plan/print-plan';
import { DestinationMap } from '@/components/command-center/destination-map';
import {
  Link,
  useNavigate,
  useRouter,
  useSearch,
} from '@tanstack/react-router';
import { useEffect, useRef } from 'react';
import { format, parseISO } from 'date-fns';
import { useCreatePlan, useMeta } from '@/api/hooks';
import { planFieldErrors } from '@/api/plan-validation';
import type { PlanInput } from '@/api/types';
import { OfferChips, type OfferEdits } from '@/components/plan/offer-controls';
import { PlanDiagnostics } from '@/components/plan/plan-diagnostics';
import { PlanDownloads } from '@/components/plan/plan-downloads';
import { LoadingState } from '@/components/ui/loading-state';
import { newPlanDefaults } from '@/lib/planning-preferences';
import { ErrorCard } from '@/components/ui/error-card';
import { EmptyState } from '@/components/ui/empty-state';
import { usePlanningStore, useSelectedPlan } from '@/api/planning-store';
import { AllocationChart } from '@/components/command-center/allocation-chart';
import { BudgetControl } from '@/components/command-center/budget-control';
import { BuyPlanTable } from '@/components/plan/buy-plan-table';
import { DecisionSummary } from '@/components/command-center/decision-summary';
import { PlanKpis } from '@/components/command-center/plan-kpis';
import { PageHeader } from '@/components/layout/page-header';
import { emptyPlanText } from '@/lib/solver';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { formatNumber } from '@/lib/format';

export default function CommandCenter() {
  const metadata = useMeta();
  const budget = usePlanningStore((state) => state.budget);
  const setBudget = usePlanningStore((state) => state.setBudget);
  const { id, query } = useSelectedPlan();
  const { line } = useSearch({ from: '/app/command-center' });
  const navigate = useNavigate({ from: '/app/command-center' });
  const router = useRouter();
  const { mutate, isPending, error: planError, variables } = useCreatePlan();
  const defaults = newPlanDefaults(
    metadata.data?.default_budget ?? 50_000_000,
    budget,
  );
  const plan = query.data;
  const started = useRef(false);
  const submit = (request: PlanInput, replace = false) => {
    mutate(
      { ...request, mode: 'fast' },
      {
        onSuccess: (result) => {
          if (router.state.location.search.plan !== id) return;
          setBudget(result.request.budget);
          void navigate({ search: { plan: result.plan_id }, replace });
        },
      },
    );
  };
  const optimize = (value: number, replace = false) =>
    submit({ ...(plan?.request ?? defaults), budget: value }, replace);
  useEffect(() => {
    if (!metadata.data || id || started.current) return;
    started.current = true;
    optimize(defaults.budget, true);
  });
  const fieldErrors = planFieldErrors(planError);
  const budgetError = fieldErrors.budget;
  const offerEdits: OfferEdits | undefined = plan && {
    request: plan.request,
    busy: isPending,
    errors: fieldErrors,
    change: (patch) => submit({ ...plan.request, ...patch }),
  };
  const inlineError =
    budgetError ||
    fieldErrors.include_offer_ids ||
    fieldErrors.exclude_offer_ids ||
    fieldErrors.locked_quantities;
  const error =
    metadata.error ?? query.error ?? (inlineError ? null : planError);
  const loading =
    metadata.isPending ||
    query.isLoading ||
    (!plan && (isPending || (!planError && !error)));
  const retry = () => {
    if (metadata.error || !metadata.data) void metadata.refetch();
    else if (query.error || query.isLoading) void query.refetch();
    else if (!isPending)
      submit(variables ?? { ...defaults, budget: defaults.budget }, !id);
  };
  const dataset = metadata.data?.dataset;
  return (
    <div className="min-w-0">
      {plan && metadata.data && <PrintPlan plan={plan} meta={metadata.data} />}
      <PageHeader
        eyebrow="Plan / your decision desk"
        title="Command Center"
        actions={
          plan && (
            <Link
              to="/app/compare"
              search={{ a: plan.plan_id }}
              className="text-sm text-info underline underline-offset-4"
            >
              Compare
            </Link>
          )
        }
        description="Put your budget to work. Review the inventory, expected returns and buying rationale before you commit."
      />
      <div className="mb-6 flex flex-wrap gap-2" aria-label="Active dataset">
        {dataset ? (
          <>
            <Badge variant="outline">
              As of {format(parseISO(dataset.as_of), 'dd MMM yyyy')}
            </Badge>
            <Badge variant="outline">Preset: {dataset.preset}</Badge>
            <Badge variant="outline">
              {format(parseISO(dataset.horizon_start), 'dd MMM yyyy')} →{' '}
              {format(parseISO(dataset.horizon_end), 'dd MMM yyyy')}
            </Badge>
          </>
        ) : (
          <Skeleton className="h-7 w-64 max-w-full" />
        )}
      </div>
      {!metadata.data ? (
        !metadata.error && <Skeleton className="mb-6 h-[224px] sm:h-[180px]" />
      ) : (
        <BudgetControl
          key={id}
          budget={plan?.request.budget ?? defaults.budget}
          pending={isPending}
          onOptimize={optimize}
          serverError={budgetError}
          serverIssue={planError}
        />
      )}
      {isPending && plan && (
        <LoadingState label="new budget estimate" height={0} retry={retry}>
          <p className="mb-4 text-sm text-subtle">
            Showing the selected plan while the new budget is evaluated.
          </p>
        </LoadingState>
      )}
      {error && (
        <ErrorCard
          error={error}
          title="Unable to load your decision desk"
          retry={retry}
        />
      )}
      {(!error || plan) && (
        <>
          <DecisionSummary plan={plan} loading={loading} />
          {(plan || loading) && <PlanKpis plan={plan} loading={loading} />}
          <DestinationMap />
          {loading ? (
            <LoadingState label="buy plan" retry={retry}>
              <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
                <Skeleton className="h-[470px]" />
                <Skeleton className="h-[470px]" />
              </div>
              <Skeleton className="h-80" />
            </LoadingState>
          ) : (
            plan && (
              <div className="space-y-5">
                <PlanDownloads plan={plan} meta={metadata.data} />
                {offerEdits && (
                  <>
                    <OfferChips edits={offerEdits} />
                    <PlanDiagnostics plan={plan} edits={offerEdits} />
                  </>
                )}
                {plan.lines.length ? (
                  <>
                    <div className="mb-6 grid min-w-0 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
                      <div id="plan-allocation">
                        <AllocationChart allocation={plan.allocation} />
                      </div>
                      <Card className="min-w-0">
                        <CardHeader>
                          <Badge variant="success">Plan ready</Badge>
                          <CardTitle>Plan summary</CardTitle>
                        </CardHeader>
                        <CardContent>
                          <dl className="space-y-5 text-sm">
                            {[
                              [
                                'Method',
                                plan.metrics.method === 'greedy_lagrangian'
                                  ? 'Fast · Greedy Lagrangian'
                                  : 'Exact · MILP CVaR',
                              ],
                              [
                                'Candidates considered',
                                formatNumber(
                                  plan.metrics.candidates_considered,
                                ),
                              ],
                              [
                                'Solve time',
                                `${formatNumber(plan.metrics.solve_ms)} ms`,
                              ],
                              ['Plan ID', plan.plan_id],
                            ].map(([label, value]) => (
                              <div key={label} className="border-b pb-4">
                                <dt className="mb-1 text-subtle">{label}</dt>
                                <dd className="font-medium break-all">
                                  {value}
                                </dd>
                              </div>
                            ))}
                          </dl>
                          <p className="mt-5 text-xs leading-relaxed text-subtle">
                            Expected outcomes are estimates. Review the demand
                            range and salvage terms for each recommendation.
                          </p>
                        </CardContent>
                      </Card>
                    </div>
                    <BuyPlanTable
                      key={plan.plan_id}
                      plan={plan}
                      meta={metadata.data}
                      offerEdits={offerEdits}
                      linkedLineId={line}
                      onCloseLinkedLine={() =>
                        void navigate({
                          search: { plan: plan.plan_id },
                          replace: true,
                        })
                      }
                    />
                  </>
                ) : (
                  <EmptyState
                    title="No inventory fits this plan"
                    description={
                      plan?.empty_reason
                        ? emptyPlanText(plan.empty_reason)
                        : 'Try another budget or review your planning constraints.'
                    }
                  />
                )}
              </div>
            )
          )}
        </>
      )}
    </div>
  );
}
