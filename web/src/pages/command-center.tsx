import { DestinationMap } from '@/components/command-center/destination-map';
import { useEffect, useRef } from 'react';
import { format, parseISO } from 'date-fns';
import { useCreatePlan, useMeta } from '@/api/hooks';
import { ApiError } from '@/api/client';
import { usePlanningStore } from '@/api/planning-store';
import { AllocationChart } from '@/components/command-center/allocation-chart';
import { BudgetControl } from '@/components/command-center/budget-control';
import { BuyPlanTable } from '@/components/command-center/buy-plan-table';
import { PlanKpis } from '@/components/command-center/plan-kpis';
import { PageHeader } from '@/components/layout/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { formatNumber } from '@/lib/format';

export default function CommandCenter() {
  const metadata = useMeta();
  const budget = usePlanningStore((state) => state.budget);
  const setBudget = usePlanningStore((state) => state.setBudget);
  const { mutate, data: plan, isPending, error: planError } = useCreatePlan();
  const started = useRef(false);
  useEffect(() => {
    if (!metadata.data || started.current) return;
    started.current = true;
    const initialBudget = budget ?? metadata.data.default_budget;
    setBudget(initialBudget);
    mutate({ budget: initialBudget, mode: 'fast' });
  }, [metadata.data, budget, setBudget, mutate]);
  const error = metadata.error ?? planError;
  const loading = metadata.isPending || isPending || (!plan && !error);
  const optimize = (value: number) => {
    setBudget(value);
    mutate({ budget: value, mode: 'fast' });
  };
  const dataset = metadata.data?.dataset;
  return (
    <div className="min-w-0">
      <PageHeader
        eyebrow="Plan / your decision desk"
        title="Command Center"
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
      {metadata.data && (
        <BudgetControl
          budget={budget ?? metadata.data.default_budget}
          pending={loading}
          onOptimize={optimize}
        />
      )}
      {error ? (
        <Card role="alert" className="mb-6 border-destructive/40 p-6">
          <h2 className="text-lg font-semibold">
            {error instanceof ApiError
              ? error.title
              : 'Unable to load your decision desk'}
          </h2>
          <p className="mt-2 text-sm text-subtle">
            {error instanceof ApiError ? error.detail : error.message}
          </p>
          <Button
            className="mt-4"
            onClick={() => {
              if (metadata.error) void metadata.refetch();
              else if (metadata.data)
                optimize(budget ?? metadata.data.default_budget);
            }}
          >
            Retry
          </Button>
        </Card>
      ) : (
        <>
          <PlanKpis plan={plan} loading={loading} />
          <DestinationMap />
          {loading ? (
            <div
              role="status"
              aria-label="Building buy plan"
              className="space-y-6"
            >
              <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
                <Skeleton className="h-[450px]" />
                <Skeleton className="h-[450px]" />
              </div>
              <Skeleton className="h-80" />
              <span className="sr-only">Building your buy plan…</span>
            </div>
          ) : (
            plan && (
              <>
                {plan.lines.length ? (
                  <>
                    <div className="mb-6 grid min-w-0 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
                      <AllocationChart allocation={plan.allocation} />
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
                    <BuyPlanTable key={plan.plan_id} plan={plan} />
                  </>
                ) : (
                  <Card className="p-8 text-center">
                    <h2 className="text-xl font-semibold">
                      No inventory fits this plan
                    </h2>
                    <p className="mt-3 text-sm text-subtle">
                      Try another budget or review your planning constraints.
                    </p>
                  </Card>
                )}
              </>
            )
          )}
        </>
      )}
    </div>
  );
}
