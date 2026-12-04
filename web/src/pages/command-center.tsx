import { PlanMetadata } from '@/components/plan/plan-metadata';
import { Button } from '@/components/ui/button';
import { deadlineDate } from '@/lib/order-deadline';
import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { GuidedDemoButton } from '@/components/guided-demo/guided-demo';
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
import { planLabel, usePlanLibrary } from '@/lib/plan-library';

export default function CommandCenter() {
  const metadata = useMeta();
  const planWrite = usePermission('plan:write');
  const budget = usePlanningStore((state) => state.budget);
  const setBudget = usePlanningStore((state) => state.setBudget);
  const { id, query, missing } = useSelectedPlan();
  const recentPlans = usePlanLibrary((state) => state.entries);
  const { line, deadline } = useSearch({ from: '/app/command-center' });
  const navigate = useNavigate({ from: '/app/command-center' });
  const router = useRouter();
  const { mutate, isPending, error: planError, variables } = useCreatePlan();
  const defaults = newPlanDefaults(
    metadata.data?.default_budget ?? 50_000_000,
    budget,
  );
  const plan = missing ? undefined : query.data;
  const started = useRef(false);
  const submit = (request: PlanInput, replace = false) => {
    if (!planWrite.allowed) return;
    mutate(
      { ...request, mode: 'fast' },
      {
        onSuccess: (result) => {
          if (router.state.location.search.plan !== id) return;
          usePlanningStore.getState().setDraft(null);
          setBudget(result.request.budget);
          void navigate({ search: { plan: result.plan_id }, replace });
        },
      },
    );
  };
  const optimize = (value: number, replace = false) =>
    submit({ ...(plan?.request ?? defaults), budget: value }, replace);
  const replan =
    plan && planWrite.allowed ? () => submit(plan.request) : undefined;
  const workspaceDate = metadata.data?.dataset.as_of;
  const changedClock =
    plan?.as_of && plan.as_of !== workspaceDate && workspaceDate
      ? workspaceDate
      : plan?.as_of !== plan?.status_as_of
        ? plan?.status_as_of
        : undefined;
  useEffect(() => {
    if (id) {
      started.current = false;
      return;
    }
    if (!planWrite.allowed || !metadata.data || started.current) return;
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
    metadata.error ??
    (missing ? null : query.error) ??
    (inlineError ? null : planError);
  const loading =
    missing ||
    metadata.isPending ||
    query.isLoading ||
    (!plan && (isPending || (!planWrite.reason && !planError && !error)));
  const retry = () => {
    if (metadata.error || !metadata.data) void metadata.refetch();
    else if (query.error || query.isLoading) void query.refetch();
    else if (!isPending)
      submit(variables ?? { ...defaults, budget: defaults.budget }, !id);
  };
  const heading = (
    <PageHeader
      eyebrow="Inventory intelligence"
      title="Command Center"
      description="Review planned inventory, expected returns and the buying rationale before you commit."
      actions={<GuidedDemoButton />}
      metadata={<PlanMetadata id={id} plan={plan} editable />}
      className="mb-4 border-b pb-4 sm:flex-row sm:items-center sm:[&_h1]:text-5xl [&>div>p:last-child]:mt-2"
    />
  );
  return (
    <div className="min-w-0">
      {plan && metadata.data && <PrintPlan plan={plan} meta={metadata.data} />}
      {heading}
      {metadata.data ? (
        <BudgetControl
          key={id}
          planPicker={
            <label className="grid w-48 max-w-full gap-2 text-sm font-medium">
              Selected plan
              <select
                className="h-10 w-full rounded-md border border-input bg-linen px-2 text-sm"
                value={id ?? ''}
                disabled={!id && !recentPlans.length}
                onChange={(event) =>
                  void navigate({ search: { plan: event.target.value } })
                }
              >
                {!id && (
                  <option value="" disabled>
                    No plan selected
                  </option>
                )}
                {id && !recentPlans.some((entry) => entry.id === id) && (
                  <option value={id}>
                    {planLabel(id, undefined, plan)} · Active
                  </option>
                )}
                {recentPlans.map((entry) => (
                  <option key={entry.id} value={entry.id}>
                    {planLabel(
                      entry.id,
                      entry,
                      entry.id === id ? plan : undefined,
                    )}
                    {entry.id === id ? ' · Active' : ''}
                  </option>
                ))}
              </select>
            </label>
          }
          planId={plan?.plan_id}
          budget={plan?.request.budget ?? defaults.budget}
          pending={isPending}
          disabled={!planWrite.allowed}
          onOptimize={optimize}
          serverError={budgetError}
          serverIssue={planError}
        />
      ) : (
        !metadata.error && <Skeleton className="h-16 max-w-2xl" />
      )}
      <PermissionNotice reason={planWrite.reason} />
      {plan?.as_of && changedClock && (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-md border border-warning/30 bg-amber-tint p-3 text-sm text-warning">
          <p role="status">
            This plan was made as of {deadlineDate(plan.as_of)}. The workspace
            is as of {deadlineDate(changedClock)}.
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={!replan || isPending}
            onClick={replan}
          >
            Replan for the workspace date
          </Button>
        </div>
      )}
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
          <div className="mt-8">
            {(plan || loading) && <PlanKpis plan={plan} loading={loading} />}
          </div>
          <div className="my-8 grid min-w-0 gap-y-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
            <div className="min-w-0 lg:pr-8">
              {loading ? (
                <Skeleton className="h-52" />
              ) : plan ? (
                <AllocationChart allocation={plan.allocation} />
              ) : null}
            </div>
            <div className="min-w-0 border-t pt-6 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-8">
              <DecisionSummary
                plan={plan}
                loading={loading}
                onReplan={replan}
                replanBusy={isPending}
              />
            </div>
          </div>
          {loading ? (
            <LoadingState label="buy plan" retry={retry}>
              <Skeleton className="h-80" />
            </LoadingState>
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
                    deadlineFilter={deadline}
                    editorial
                    onPrint={() => window.print()}
                    actions={
                      <Link
                        to="/app/compare"
                        search={{ a: plan.plan_id }}
                        className="inline-flex min-h-8 items-center rounded-md px-2 text-sm font-medium text-info underline-offset-4 hover:underline"
                      >
                        Compare
                      </Link>
                    }
                    onCloseLinkedLine={() =>
                      void navigate({
                        search: { plan: plan.plan_id, deadline },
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
          <div className="mt-8 border-t pt-6">
            <DestinationMap
              badge={
                plan &&
                !loading && (
                  <span className="text-xs font-medium text-accent-text">
                    {plan.lines.length ? 'Plan ready' : 'No purchases'}
                  </span>
                )
              }
              footer={
                plan &&
                !loading && (
                  <div className="mt-4 border-t pt-4">
                    <dl aria-label="Plan summary" className="text-sm">
                      <div>
                        <dt className="text-subtle">Candidates</dt>
                        <dd>
                          {formatNumber(plan.metrics.candidates_considered)}
                        </dd>
                      </div>
                    </dl>
                    <p className="mt-2 text-xs text-subtle">
                      Expected outcomes are estimates. Review the demand range
                      and salvage terms for each line.
                    </p>
                  </div>
                )
              }
            />
          </div>
        </>
      )}
    </div>
  );
}
