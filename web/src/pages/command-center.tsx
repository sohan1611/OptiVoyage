import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { PrintPlan } from '@/components/plan/print-plan';
import { DestinationMap } from '@/components/command-center/destination-map';
import {
  Link,
  useNavigate,
  useRouter,
  useSearch,
} from '@tanstack/react-router';
import { useEffect, useRef } from 'react';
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
import { Skeleton } from '@/components/ui/skeleton';
import { formatNumber } from '@/lib/format';

export default function CommandCenter() {
  const metadata = useMeta();
  const planWrite = usePermission('plan:write');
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
    if (!planWrite.allowed) return;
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
    if (!planWrite.allowed || !metadata.data || id || started.current) return;
    started.current = true;
    optimize(defaults.budget, true);
  });
  const fieldErrors = planFieldErrors(planError);
  const budgetError = fieldErrors.budget;
  const offerEdits: OfferEdits | undefined = plan && {
    request: plan.request,
    busy: isPending || !planWrite.allowed,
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
    (!plan && (isPending || (!planWrite.reason && !planError && !error)));
  const retry = () => {
    if (metadata.error || !metadata.data) void metadata.refetch();
    else if (query.error || query.isLoading) void query.refetch();
    else if (!isPending)
      submit(variables ?? { ...defaults, budget: defaults.budget }, !id);
  };
  return (
    <div className="min-w-0">
      {plan && metadata.data && <PrintPlan plan={plan} meta={metadata.data} />}
      <PageHeader
        eyebrow="Plan / your decision desk"
        title="Command Center"
        actions={
          !metadata.data ? (
            !metadata.error && (
              <Skeleton className="h-[104px] w-full max-w-[560px] rounded-[28px] sm:h-[64px]" />
            )
          ) : (
            <BudgetControl
              key={id}
              budget={plan?.request.budget ?? defaults.budget}
              pending={isPending}
              disabled={!planWrite.allowed}
              onOptimize={optimize}
              serverError={budgetError}
              serverIssue={planError}
            />
          )
        }
        description="Put your budget to work. Review the inventory, expected returns and buying rationale before you commit."
      />
      <PermissionNotice reason={planWrite.reason} />
      {!plan && !loading && planWrite.reason && (
        <p className="mb-4 text-sm text-subtle">
          Open a saved plan using the page switcher to review its
          recommendations.
        </p>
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
          {(plan || loading) && <PlanKpis plan={plan} loading={loading} />}
          <div className="mb-8 grid min-w-0 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
            {loading ? (
              <Skeleton className="h-[460px] rounded-[28px]" />
            ) : plan?.lines.length ? (
              <div id="plan-allocation" className="min-w-0">
                <AllocationChart allocation={plan.allocation} />
              </div>
            ) : null}
            <div
              className={
                plan?.lines.length || loading
                  ? 'min-w-0'
                  : 'min-w-0 lg:col-span-2'
              }
            >
              <DestinationMap
                badge={
                  plan &&
                  !loading && (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-peach px-3 py-1 text-xs font-semibold">
                      <span
                        aria-hidden="true"
                        className="size-1.5 rounded-full bg-coral-deep"
                      />
                      {plan.lines.length ? 'Plan ready' : 'No purchases'}
                    </span>
                  )
                }
                footer={
                  plan &&
                  !loading && (
                    <div className="mt-4 grid gap-4 rounded-[22px] bg-card p-5">
                      <dl
                        aria-label="Plan summary"
                        className="grid gap-4 sm:grid-cols-3"
                      >
                        {[
                          [
                            'Method',
                            plan.metrics.method === 'greedy_lagrangian'
                              ? 'Fast · Greedy Lagrangian'
                              : 'Exact · MILP CVaR',
                          ],
                          [
                            'Candidates',
                            formatNumber(plan.metrics.candidates_considered),
                          ],
                          [
                            'Solve time',
                            `${formatNumber(plan.metrics.solve_ms)} ms`,
                          ],
                        ].map(([label, value], index) => (
                          <div key={label} className="min-w-0">
                            <dt className="text-[11px] font-semibold tracking-[0.12em] text-subtle uppercase">
                              {label}
                            </dt>
                            <dd
                              className={
                                index === 2
                                  ? 'mt-1 font-semibold text-coral-deep'
                                  : 'mt-1 font-semibold'
                              }
                            >
                              {value}
                            </dd>
                          </div>
                        ))}
                      </dl>
                      <p className="text-xs text-subtle">
                        Plan {plan.plan_id} · Expected outcomes are estimates;
                        review the demand range and salvage terms for each line.
                      </p>
                    </div>
                  )
                }
              />
            </div>
          </div>
          {loading ? (
            <div className="space-y-6">
              <LoadingState label="buy plan" retry={retry}>
                <Skeleton className="h-80 rounded-[28px]" />
              </LoadingState>
              <DecisionSummary plan={plan} loading={loading} />
            </div>
          ) : (
            plan && (
              <div className="space-y-6">
                {plan.lines.length ? (
                  <BuyPlanTable
                    key={plan.plan_id}
                    plan={plan}
                    meta={metadata.data}
                    offerEdits={offerEdits}
                    linkedLineId={line}
                    actions={
                      <Link
                        to="/app/compare"
                        search={{ a: plan.plan_id }}
                        className="inline-flex h-9 items-center rounded-full px-3 text-sm font-medium text-info underline-offset-4 hover:underline"
                      >
                        Compare
                      </Link>
                    }
                    onCloseLinkedLine={() =>
                      void navigate({
                        search: { plan: plan.plan_id },
                        replace: true,
                      })
                    }
                  />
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
                <DecisionSummary plan={plan} loading={loading} />
                <PlanDownloads plan={plan} meta={metadata.data} />
                {offerEdits && (
                  <>
                    <OfferChips edits={offerEdits} />
                    <PlanDiagnostics plan={plan} edits={offerEdits} />
                  </>
                )}
              </div>
            )
          )}
        </>
      )}
    </div>
  );
}
