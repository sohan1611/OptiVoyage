import { PlanMetadata } from '@/components/plan/plan-metadata';
import { SkeletonGrid } from '@/components/ui/skeleton-grid';
import { useCapability } from '@/api/capabilities';
import { CapabilityNotice } from '@/components/ui/capability-notice';
import { PrintPlan } from '@/components/plan/print-plan';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { useJobSession } from '@/api/job-session';
import { planFieldErrors } from '@/api/plan-validation';
import { newPlanDefaults } from '@/lib/planning-preferences';
import { temporaryStorage } from '@/lib/provenance';
import { rememberPlan } from '@/lib/plan-library';
import { ApiError } from '@/api/client';
import { queryKeys, useDestinations, useMeta, usePlan } from '@/api/hooks';
import {
  useCreateFrontier,
  useExactPlan,
  useFastPlan,
  useFrontier,
  useJob,
} from '@/api/optimizer-hooks';
import {
  cachedPlanMissing,
  useMissingPlan,
  usePlanningStore,
  useSelectedPlan,
} from '@/api/planning-store';
import { toFrontierRequest, toPlanRequest } from '@/api/requests';
import type {
  MetaResponse,
  PlanRequest,
  PlanResponse,
  Problem,
} from '@/api/types';
import { PageHeader } from '@/components/layout/page-header';
import { AllocationCharts, FrontierChart } from '@/components/optimizer/charts';
import { OptimizerControls } from '@/components/optimizer/controls';
import {
  JobProgress,
  OptimizerError,
} from '@/components/optimizer/job-progress';
import { OptimizerKpis, PlanDelta } from '@/components/optimizer/results';
import { PlanDownloads } from '@/components/plan/plan-downloads';
import { BuyPlanTable } from '@/components/plan/buy-plan-table';
import { OfferChips, type OfferEdits } from '@/components/plan/offer-controls';
import { PlanDiagnostics } from '@/components/plan/plan-diagnostics';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

function jobError(problem: Problem | null | undefined) {
  return problem
    ? new ApiError(problem.status, problem)
    : new Error('The job failed. Retry the optimization.');
}
export default function Optimizer() {
  const { budget, risk_aversion, include_offer_ids } = useSearch({
    from: '/app/optimizer',
  });
  const filters = {
    ...(budget === undefined ? {} : { budget }),
    ...(risk_aversion === undefined ? {} : { risk_aversion }),
  };
  return (
    <OptimizerWorkspace
      key={JSON.stringify(filters)}
      filters={filters}
      shortlist={include_offer_ids}
    />
  );
}

function OptimizerWorkspace({
  filters,
  shortlist,
}: {
  filters: Partial<PlanRequest>;
  shortlist?: string[];
}) {
  const navigate = useNavigate({ from: '/app/optimizer' });
  const planWrite = usePermission('plan:write');
  const [constraints, setConstraints] = useState(filters);
  const [budgetInvalid, setBudgetInvalid] = useState(false);
  const {
    id: selectedId,
    query: selected,
    select,
    missing: selectedMissing,
  } = useSelectedPlan();
  const cache = useQueryClient();
  const metadata = useMeta();
  const destinations = useDestinations();
  const storedBudget = usePlanningStore((state) => state.budget);
  const setBudget = usePlanningStore((state) => state.setBudget);
  useEffect(() => {
    if (constraints.budget !== undefined && constraints.budget !== storedBudget)
      setBudget(constraints.budget);
    else if (storedBudget === null && metadata.data)
      setBudget(constraints.budget ?? metadata.data.default_budget);
  }, [storedBudget, metadata.data, setBudget, constraints.budget]);
  const [previousPlan, setPreviousPlan] = useState<PlanResponse>();

  const defaults = newPlanDefaults(
    metadata.data?.default_budget ?? 50_000_000,
    storedBudget,
  );
  const request = toPlanRequest({
    ...defaults,
    ...constraints,
    mode: 'fast',
    include_offer_ids: shortlist,
  });
  const fast = useFastPlan(
    request,
    planWrite.allowed && Boolean(metadata.data) && !budgetInvalid,
  );
  const exact = useExactPlan();
  const exactSubmission = useJobSession('exact');
  const exactJob = useJob(exactSubmission.accepted);
  const exactPlanId =
    exactJob.data?.status === 'succeeded' &&
    exactJob.data.result_type === 'plan'
      ? (exactJob.data.result_id ?? undefined)
      : undefined;
  const exactResult = usePlan(exactPlanId);
  const exactMissing = useMissingPlan(exactPlanId, exactResult.error);
  const [exactOrigin, setExactOrigin] = useState<{
    jobId: string;
    dataset: MetaResponse['dataset'] | undefined;
  }>();
  const exactSaved = exactResult.error ? undefined : exactResult.data;
  const exactJobId = exactSubmission.accepted?.job_id;
  useEffect(() => {
    if (exactSaved)
      rememberPlan(
        exactSaved,
        exactOrigin?.jobId === exactJobId ? exactOrigin?.dataset : undefined,
      );
  }, [exactSaved, exactJobId, exactOrigin]);
  const exactMatches = Boolean(exactSubmission.requestKey === fast.requestKey);
  const exactPlan =
    exactMatches && !exactMissing ? exactResult.data : undefined;
  const holdingPrevious = Boolean(fast.isUpdating || fast.error);
  const previous =
    previousPlan && !cachedPlanMissing(cache, previousPlan.plan_id)
      ? previousPlan
      : undefined;
  const plan =
    exactPlan ??
    (holdingPrevious ? (previous ?? fast.data) : fast.data) ??
    (planWrite.reason && !selectedMissing ? selected.data : undefined);
  useEffect(() => {
    if (selectedId || !plan || fast.isUpdating) return;
    const key = queryKeys.plan(plan.plan_id);
    if (!cache.getQueryData(key)) cache.setQueryData(key, plan);
    select(plan.plan_id, true);
  }, [selectedId, plan, fast.isUpdating, cache, select]);
  const displayingExact = plan?.request.mode === 'exact';
  const frontierRequest = toFrontierRequest(request);
  const frontierKey = JSON.stringify(frontierRequest);
  const frontier = useCreateFrontier();
  const customFrontier = useCapability('custom_frontier');
  const frontierSubmission = useJobSession('frontier');
  const frontierJob = useJob(frontierSubmission.accepted);
  const frontierMatches = frontierSubmission.requestKey === frontierKey;
  const frontierResult = useFrontier(
    frontierJob.data?.status === 'succeeded' &&
      frontierJob.data.result_type === 'frontier'
      ? (frontierJob.data.result_id ?? undefined)
      : undefined,
  );
  const launchExact = () => {
    if (
      planWrite.allowed &&
      !invalid &&
      fast.data &&
      !fast.isUpdating &&
      !fast.error &&
      !exact.isPending &&
      !exactJob.isRunning
    )
      exact.mutate(
        { request, baseline: fast.data },
        {
          onSuccess: (job) => {
            setExactOrigin({
              jobId: job.job_id,
              dataset: metadata.data?.dataset,
            });
            exactSubmission.remember(job, fast.requestKey);
          },
        },
      );
  };
  const launchFrontier = () => {
    if (
      planWrite.allowed &&
      !invalid &&
      !frontier.isPending &&
      !frontierJob.isRunning
    )
      frontier.mutate(frontierRequest, {
        onSuccess: (job) => frontierSubmission.remember(job, frontierKey),
      });
  };
  const update = (patch: Partial<PlanRequest>) => {
    if (!planWrite.allowed) return;
    if (plan) setPreviousPlan(plan);
    if (patch.budget !== undefined) setBudget(patch.budget);
    setConstraints((current) => ({ ...current, ...patch }));
  };
  const sourceError = metadata.error ?? destinations.error;
  const fieldErrors = {
    ...planFieldErrors(fast.isUpdating ? null : fast.error),
    ...planFieldErrors(
      JSON.stringify(exact.variables?.request) === fast.requestKey
        ? exact.error
        : null,
    ),
    ...planFieldErrors(
      JSON.stringify(frontier.variables) === frontierKey
        ? frontier.error
        : null,
    ),
  };
  const offerEdits: OfferEdits = {
    request,
    busy: !planWrite.allowed || fast.isUpdating || budgetInvalid,
    errors: fieldErrors,
    change: ({ include_offer_ids, ...patch }) => {
      update(patch);
      if (include_offer_ids === null)
        void navigate({
          search: (search) => ({ ...search, include_offer_ids: undefined }),
          replace: true,
        });
    },
  };
  const invalid = budgetInvalid || Object.keys(fieldErrors).length > 0;
  const exportAllowed = Boolean(plan && plan.plan_id === selectedId);
  return (
    <div className="min-w-0">
      {plan && exportAllowed && <PrintPlan plan={plan} meta={metadata.data} />}
      <PageHeader
        eyebrow="Plan / Put capital to work"
        title="Optimizer Studio"
        metadata={
          <PlanMetadata
            id={selectedId}
            plan={plan}
            active={!plan || plan.plan_id === selectedId}
            context="Optimization result plan"
          />
        }
        description="Explore the trade-off between expected returns and portfolio downside, then run an exact risk-aware allocation."
      />
      <PermissionNotice reason={planWrite.reason} />
      {!sourceError && (metadata.isPending || destinations.isPending) && (
        <QueryState
          label="planning inputs"
          error={null}
          retry={() => {
            void metadata.refetch();
            void destinations.refetch();
          }}
          height={72}
        />
      )}
      {sourceError && (
        <div className="mb-5">
          <OptimizerError
            error={sourceError}
            retry={() => {
              void metadata.refetch();
              void destinations.refetch();
            }}
          />
        </div>
      )}
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(15rem,17.5rem)_minmax(0,1fr)]">
        <OptimizerControls
          request={request}
          destinations={destinations.data?.items ?? []}
          onChange={update}
          onBudgetInvalid={setBudgetInvalid}
          fieldErrors={fieldErrors}
          onExact={launchExact}
          readOnly={!planWrite.allowed}
          exactDisabled={
            !planWrite.allowed ||
            invalid ||
            !fast.data ||
            fast.isUpdating ||
            Boolean(fast.error) ||
            exact.isPending ||
            exactJob.isRunning ||
            Boolean(sourceError)
          }
        />
        <div className="min-w-0 space-y-5 lg:border-l lg:pl-6">
          <OfferChips edits={offerEdits} />
          <div className="flex min-h-7 flex-wrap items-center gap-3">
            {plan && (
              <Badge variant={displayingExact ? 'success' : 'info'}>
                {displayingExact ? 'Exact · risk-aware' : 'Fast estimate'}
              </Badge>
            )}
            {fast.isUpdating && (
              <span role="status" className="text-xs text-subtle">
                {fast.data
                  ? 'Updating fast estimate…'
                  : 'Preparing fast estimate…'}
              </span>
            )}
            {exact.isPending && (
              <QueryState
                label="exact optimization submission"
                error={null}
                retry={launchExact}
                height={72}
              />
            )}
          </div>
          {fast.error && (
            <>
              <OptimizerError
                error={fast.error}
                retry={() => void fast.refetch()}
              />
              {plan && (
                <p role="status" className="text-sm text-subtle">
                  Showing the last valid plan. Review the planning inputs and
                  retry.
                </p>
              )}
            </>
          )}
          {exact.error && (
            <OptimizerError error={exact.error} retry={launchExact} />
          )}
          {exactJob.error && (
            <OptimizerError
              error={exactJob.error}
              retry={() => {
                exactJob.retryWatching();
              }}
            />
          )}
          {exactSubmission.accepted && !exactMissing && (
            <JobProgress
              key={exactSubmission.accepted.job_id}
              accepted={exactSubmission.accepted}
              tracker={exactJob}
              title="Exact optimization"
              restart={launchExact}
            />
          )}
          {exactSubmission.accepted && !exactMissing && !exactMatches && (
            <div className="flex flex-wrap items-center gap-2 text-xs text-subtle">
              <p>
                Controls changed since the exact run. Its result applies to the
                earlier settings.
              </p>
              {exactResult.data && (
                <Button asChild variant="outline" size="sm">
                  <Link
                    to="/app/command-center"
                    search={{ plan: exactResult.data.plan_id }}
                  >
                    View completed plan
                  </Link>
                </Button>
              )}
            </div>
          )}
          {exactJob.data?.status === 'failed' && (
            <OptimizerError
              error={jobError(exactJob.data.error)}
              retry={launchExact}
            />
          )}
          {exactJob.data?.status === 'succeeded' && exactResult.isLoading && (
            <QueryState
              label="exact plan"
              error={null}
              retry={() => void exactResult.refetch()}
              height={72}
            />
          )}
          {exactResult.error && !exactMissing && (
            <OptimizerError
              error={exactResult.error}
              retry={() => {
                void exactResult.refetch();
              }}
            />
          )}
          <OptimizerKpis
            plan={plan}
            loading={fast.isUpdating && !sourceError && !fast.error}
          />
          <Card appearance="section" className="overflow-hidden">
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Efficient frontier</CardTitle>
                <p className="mt-2 text-xs text-subtle">
                  Expected profit against worst 5% average loss across six risk
                  appetites. Negative loss means tail profit.
                </p>
              </div>
              <Button
                variant="outline"
                disabled={
                  !planWrite.allowed ||
                  !metadata.data ||
                  invalid ||
                  Boolean(sourceError) ||
                  frontier.isPending ||
                  frontierJob.isRunning
                }
                onClick={launchFrontier}
              >
                Compute frontier
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              <CapabilityNotice
                capability={customFrontier}
                feature="Custom frontier settings"
              />
              {frontier.error && (
                <OptimizerError error={frontier.error} retry={launchFrontier} />
              )}
              {frontierJob.error && (
                <OptimizerError
                  error={frontierJob.error}
                  retry={() => {
                    frontierJob.retryWatching();
                  }}
                />
              )}
              {frontierSubmission.accepted && (
                <JobProgress
                  key={frontierSubmission.accepted.job_id}
                  accepted={frontierSubmission.accepted}
                  tracker={frontierJob}
                  title="Frontier computation"
                  restart={launchFrontier}
                />
              )}
              {frontierJob.data?.status === 'failed' && (
                <OptimizerError
                  error={jobError(frontierJob.data.error)}
                  retry={launchFrontier}
                />
              )}
              {frontierResult.error && (
                <OptimizerError
                  error={frontierResult.error}
                  retry={() => {
                    void frontierResult.refetch();
                  }}
                />
              )}
              {frontier.isPending || frontierResult.isFetching ? (
                <QueryState
                  label="efficient frontier"
                  error={null}
                  retry={
                    frontierResult.isFetching
                      ? () => void frontierResult.refetch()
                      : launchFrontier
                  }
                  height={388}
                />
              ) : frontierMatches && frontierResult.data ? (
                <FrontierChart
                  frontier={frontierResult.data}
                  lambda={request.risk_aversion}
                />
              ) : (
                <EmptyState
                  title="Explore the efficient frontier"
                  description={
                    frontierSubmission.accepted && !frontierMatches
                      ? 'Constraints changed. Compute a new frontier for these settings.'
                      : 'Compute the frontier to find the knee between profit and downside risk.'
                  }
                />
              )}
            </CardContent>
          </Card>
          <div className="border-t pt-4">
            <h2 className="mb-3 text-lg font-semibold">
              Allocation and buy lines
            </h2>
            {!plan && fast.isUpdating && !fast.error && !sourceError ? (
              <QueryState
                label="allocation"
                error={null}
                retry={() => void fast.refetch()}
                height={450}
              >
                <SkeletonGrid
                  count={2}
                  className="grid min-w-0 gap-5 2xl:grid-cols-2"
                  heightClass="h-[450px]"
                />
              </QueryState>
            ) : plan?.lines.length ? (
              <AllocationCharts plan={plan} />
            ) : (
              <EmptyState
                title={
                  plan
                    ? 'No inventory fits these constraints'
                    : 'Ready to explore your allocation'
                }
                description={
                  plan
                    ? 'Broaden the destination or kind filters, or raise the concentration caps.'
                    : planWrite.reason
                      ? 'Open a saved plan from the page switcher to review its allocation.'
                      : 'Set your budget and risk appetite to build a fast estimate.'
                }
              />
            )}
          </div>
          {plan && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-3">
                <p className="text-sm text-subtle">{temporaryStorage}</p>
                {selectedId !== plan.plan_id && (
                  <Button
                    variant="outline"
                    onClick={() => select(plan.plan_id)}
                  >
                    Use this plan
                  </Button>
                )}
              </div>
              {!exportAllowed && (
                <p role="status" className="text-sm text-subtle">
                  Use this plan for exports and downstream analysis.
                </p>
              )}
              {plan.lines.length > 0 && (
                <BuyPlanTable
                  key={plan.plan_id}
                  plan={plan}
                  meta={metadata.data}
                  exportAllowed={exportAllowed}
                  offerEdits={offerEdits}
                  editorial
                  onPrint={exportAllowed ? () => window.print() : undefined}
                />
              )}
              {exactPlan && exact.variables && (
                <PlanDelta
                  plan={exactPlan}
                  baseline={exact.variables.baseline}
                />
              )}

              <PlanDiagnostics plan={plan} edits={offerEdits} />
              {exportAllowed && (
                <PlanDownloads plan={plan} meta={metadata.data} />
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
