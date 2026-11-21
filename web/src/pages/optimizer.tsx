import { SkeletonGrid } from '@/components/ui/skeleton-grid';
import { PrintPlan } from '@/components/plan/print-plan';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import { optimizerSearch } from '@/components/optimizer/search';
import { useEffect, useMemo, useState } from 'react';
import { ApiError } from '@/api/client';
import { useDestinations, useMeta, usePlan } from '@/api/hooks';
import {
  useCreateFrontier,
  useExactPlan,
  useFastPlan,
  useFrontier,
  useJob,
} from '@/api/optimizer-hooks';
import { usePlanningStore } from '@/api/planning-store';
import { toFrontierRequest, toPlanRequest } from '@/api/requests';
import type { PlanRequest, PlanResponse, Problem } from '@/api/types';
import { PageHeader } from '@/components/layout/page-header';
import { AllocationCharts, FrontierChart } from '@/components/optimizer/charts';
import { OptimizerControls } from '@/components/optimizer/controls';
import {
  JobProgress,
  OptimizerError,
} from '@/components/optimizer/job-progress';
import { OptimizerKpis, PlanDelta } from '@/components/optimizer/results';
import { BuyPlanTable } from '@/components/plan/buy-plan-table';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

function jobError(problem: Problem | null | undefined) {
  return problem
    ? new ApiError(problem.status, problem)
    : new Error('The job failed. Retry the optimization.');
}
export default function Optimizer() {
  const [constraints, setConstraints] = useState<Partial<PlanRequest>>(() =>
    optimizerSearch(window.location.search),
  );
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

  const budget =
    constraints.budget ??
    storedBudget ??
    metadata.data?.default_budget ??
    50_000_000;
  const request = useMemo(
    () => toPlanRequest({ ...constraints, budget, mode: 'fast' }),
    [budget, constraints],
  );
  const fast = useFastPlan(request, Boolean(metadata.data));
  const exact = useExactPlan();
  const exactJob = useJob(exact.data);
  const exactResult = usePlan(
    exactJob.data?.status === 'succeeded' &&
      exactJob.data.result_type === 'plan'
      ? (exactJob.data.result_id ?? undefined)
      : undefined,
  );
  const exactMatches = Boolean(
    exact.variables &&
    JSON.stringify(exact.variables.request) === fast.requestKey,
  );
  const exactPlan = exactMatches ? exactResult.data : undefined;
  const plan =
    exactPlan ?? (fast.isUpdating ? (previousPlan ?? fast.data) : fast.data);
  const displayingExact = plan?.request.mode === 'exact';
  const frontierRequest = toFrontierRequest(request);
  const frontierKey = JSON.stringify(frontierRequest);
  const frontier = useCreateFrontier();
  const frontierJob = useJob(frontier.data);
  const frontierMatches = Boolean(
    frontier.variables && JSON.stringify(frontier.variables) === frontierKey,
  );
  const frontierResult = useFrontier(
    frontierMatches &&
      frontierJob.data?.status === 'succeeded' &&
      frontierJob.data.result_type === 'frontier'
      ? (frontierJob.data.result_id ?? undefined)
      : undefined,
  );
  const launchExact = () => {
    if (fast.data && !fast.isUpdating && !fast.error)
      exact.mutate({ request, baseline: fast.data });
  };
  const launchFrontier = () => frontier.mutate(frontierRequest);
  const update = (patch: Partial<PlanRequest>) => {
    if (plan) setPreviousPlan(plan);
    if (patch.budget !== undefined) setBudget(patch.budget);
    setConstraints((current) => ({ ...current, ...patch }));
  };
  const sourceError = metadata.error ?? destinations.error;
  return (
    <div className="min-w-0">
      {plan && <PrintPlan plan={plan} asOf={metadata.data?.dataset.as_of} />}
      <PageHeader
        eyebrow="Plan / Put capital to work"
        title="Optimizer Studio"
        description="Explore the trade-off between expected returns and portfolio downside, then run an exact risk-aware allocation."
      />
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
      <div className="grid min-w-0 items-start gap-6 xl:grid-cols-[minmax(16rem,19rem)_minmax(0,1fr)]">
        <OptimizerControls
          request={request}
          destinations={destinations.data?.items ?? []}
          onChange={update}
          onExact={launchExact}
          exactDisabled={
            !fast.data ||
            fast.isUpdating ||
            Boolean(fast.error) ||
            exact.isPending ||
            exactJob.isRunning ||
            Boolean(sourceError)
          }
        />
        <div className="min-w-0 space-y-5">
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
              <span role="status" className="text-xs text-subtle">
                Submitting exact optimization…
              </span>
            )}
          </div>
          {fast.error && (
            <OptimizerError
              error={fast.error}
              retry={() => {
                void fast.refetch();
              }}
            />
          )}
          {exact.error && (
            <OptimizerError error={exact.error} retry={launchExact} />
          )}
          {exactJob.error && (
            <OptimizerError
              error={exactJob.error}
              retry={() => {
                void exactJob.refetch();
              }}
            />
          )}
          {exact.data && (
            <JobProgress
              key={exact.data.job_id}
              accepted={exact.data}
              tracker={exactJob}
              title="Exact optimization"
            />
          )}
          {exact.data && !exactMatches && (
            <p className="text-xs text-subtle">
              Controls changed since the exact run. Its result applies to the
              earlier settings.
            </p>
          )}
          {exactJob.data?.status === 'failed' && (
            <OptimizerError
              error={jobError(exactJob.data.error)}
              retry={launchExact}
            />
          )}
          {exactResult.error && (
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
          {exactPlan && exact.variables && (
            <PlanDelta plan={exactPlan} baseline={exact.variables.baseline} />
          )}
          {!plan && fast.isUpdating ? (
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
                  : 'Set your budget and risk appetite to build a fast estimate.'
              }
            />
          )}
          <Card className="min-w-0 overflow-hidden">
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
                  !metadata.data ||
                  Boolean(sourceError) ||
                  frontier.isPending ||
                  frontierJob.isRunning
                }
                onClick={launchFrontier}
              >
                Compute frontier
              </Button>
            </CardHeader>
            <CardContent className="min-h-[420px] space-y-4">
              {frontier.isPending && (
                <p role="status" className="text-sm text-subtle">
                  Submitting frontier computation…
                </p>
              )}
              {frontier.error && (
                <OptimizerError error={frontier.error} retry={launchFrontier} />
              )}
              {frontierJob.error && (
                <OptimizerError
                  error={frontierJob.error}
                  retry={() => {
                    void frontierJob.refetch();
                  }}
                />
              )}
              {frontier.data && (
                <JobProgress
                  key={frontier.data.job_id}
                  accepted={frontier.data}
                  tracker={frontierJob}
                  title="Frontier computation"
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
              {frontier.isPending ||
              frontierJob.isRunning ||
              frontierResult.isFetching ? (
                <QueryState
                  label="efficient frontier"
                  error={null}
                  retry={launchFrontier}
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
                    frontier.data && !frontierMatches
                      ? 'Constraints changed. Compute a new frontier for these settings.'
                      : 'Compute the frontier to find the knee between profit and downside risk.'
                  }
                />
              )}
            </CardContent>
          </Card>
          {plan && plan.lines.length > 0 && (
            <BuyPlanTable key={plan.plan_id} plan={plan} />
          )}
        </div>
      </div>
    </div>
  );
}
