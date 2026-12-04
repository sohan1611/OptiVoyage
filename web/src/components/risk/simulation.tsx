import { tailLossLabel } from '@/lib/glossary';
import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import { useState } from 'react';
import { PlanContextWarning } from '@/components/plan/plan-context-warning';
import { useSimulateRisk, useStressTests } from '@/api/analysis-hooks';
import type { PlanResponse } from '@/api/types';
import { AnalysisState } from '@/components/plan/analysis-state';
import { Button } from '@/components/ui/button';
import { buttonVariants } from '@/components/ui/button-variants';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatPct } from '@/lib/format';
import { RiskResults } from './results';
import { isUnavailable, useCapability } from '@/api/capabilities';
import { CapabilityNotice } from '@/components/ui/capability-notice';

export function RiskSimulation({ plan }: { plan: PlanResponse }) {
  const tests = useStressTests();
  const simulation = useSimulateRisk();
  const planWrite = usePermission('plan:write');
  const stressCapability = useCapability('stress_tests');
  const stressDisabled = isUnavailable(stressCapability);
  const [selection, setSelection] = useState<{
    planId: string;
    ids: string[];
  }>();
  const selected =
    !stressDisabled && selection?.planId === plan.plan_id ? selection.ids : [];
  const simulate = () => {
    if (!planWrite.allowed) return;
    simulation.mutate({
      plan_id: plan.plan_id,
      n_scenarios: 10_000,
      seed: 42,
      stress_ids: selected,
    });
  };
  const previousPlanId =
    simulation.data?.plan_id ?? simulation.variables?.plan_id;
  const matchesPlan = previousPlanId === plan.plan_id;
  const matches =
    matchesPlan &&
    JSON.stringify(simulation.variables?.stress_ids) ===
      JSON.stringify(selected);
  const report = matches ? simulation.data : undefined;
  const stressQuery = new URLSearchParams({
    budget: String(plan.request.budget),
    risk_aversion: String(plan.request.risk_aversion + 0.5),
  });
  return (
    <div className="space-y-8">
      <Card appearance="section" data-guided-demo="stress-tests">
        <CardHeader>
          <CardTitle>Stress tests</CardTitle>
          <p className="text-sm text-subtle">
            Select shocks, then simulate the baseline portfolio and compare each
            shock's individual effect.
          </p>
        </CardHeader>
        <CardContent className="space-y-4">
          <PermissionNotice reason={planWrite.reason} />
          <CapabilityNotice
            capability={stressCapability}
            feature="Stress overlays"
          />
          {tests.data ? (
            tests.data.length ? (
              <fieldset
                className="flex flex-wrap gap-x-8 gap-y-4"
                disabled={!planWrite.allowed || simulation.isPending}
              >
                <legend className="sr-only">Scenario shocks</legend>
                {tests.data.map((test) => (
                  <label
                    key={test.stress_id}
                    htmlFor={`stress-${test.stress_id}`}
                    aria-label={test.label}
                    className="flex max-w-xs cursor-pointer items-start gap-2.5"
                  >
                    <input
                      id={`stress-${test.stress_id}`}
                      type="checkbox"
                      className="mt-1 accent-primary"
                      disabled={stressDisabled}
                      checked={selected.includes(test.stress_id)}
                      onChange={(event) =>
                        setSelection({
                          planId: plan.plan_id,
                          ids: event.target.checked
                            ? [...selected, test.stress_id].sort()
                            : selected.filter((id) => id !== test.stress_id),
                        })
                      }
                    />
                    <span>
                      <span className="block text-sm font-medium">
                        {test.label}
                      </span>
                      <span className="mt-1 block text-xs text-subtle">
                        {test.description}
                      </span>
                    </span>
                  </label>
                ))}
              </fieldset>
            ) : (
              <EmptyState
                title="No stress tests available"
                description="You can still simulate the baseline plan."
              />
            )
          ) : (
            <AnalysisState
              label="stress tests"
              error={tests.error}
              retry={() => {
                void tests.refetch();
              }}
            />
          )}
          <div className="flex flex-wrap items-center gap-3">
            <Button
              onClick={simulate}
              disabled={!planWrite.allowed || simulation.isPending}
            >
              {simulation.isPending
                ? 'Simulating scenarios…'
                : 'Simulate 10,000 scenarios'}
            </Button>
            {planWrite.allowed && (
              <a
                className={buttonVariants({ variant: 'outline' })}
                href={`/app/optimizer?${stressQuery.toString()}&plan=${encodeURIComponent(plan.plan_id)}`}
              >
                Re-optimize under stress
              </a>
            )}
          </div>
          {simulation.isPending && (
            <p role="status" className="text-sm text-subtle">
              Simulating the selected shocks…
            </p>
          )}
        </CardContent>
      </Card>
      {previousPlanId && !matchesPlan && (
        <PlanContextWarning planId={previousPlanId} recompute={simulate} />
      )}
      {matches && simulation.error && (
        <AnalysisState
          label="risk simulation"
          error={simulation.error}
          retry={simulate}
        />
      )}
      {simulation.isPending && matchesPlan ? (
        <QueryState
          label="risk simulation"
          error={null}
          retry={simulate}
          height={500}
        />
      ) : report ? (
        <>
          <RiskResults
            report={report}
            plan={plan}
            stressResults={
              <Card appearance="section" className="overflow-hidden">
                <CardHeader>
                  <CardTitle>Stress results</CardTitle>
                  <p className="text-xs text-subtle">
                    Each shock compared with the simulated baseline. The
                    distribution shows the baseline. CVaR is the worst 5%
                    average loss; negative values mean tail profit.
                  </p>
                </CardHeader>
                <CardContent>
                  {report.stress_results.length ? (
                    <Table aria-label="Stress results">
                      <TableHeader>
                        <TableRow>
                          {[
                            'Stress test',
                            'Δ profit',
                            tailLossLabel,
                            'P(loss)',
                          ].map((label) => (
                            <TableHead key={label} scope="col">
                              <GlossaryLabel label={label} />
                            </TableHead>
                          ))}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {report.stress_results.map((result) => (
                          <TableRow key={result.stress_id}>
                            <TableCell className="font-medium">
                              {result.label}
                            </TableCell>
                            <TableCell
                              className={
                                'tabular-nums' +
                                (result.delta_profit < 0
                                  ? ' text-destructive'
                                  : '')
                              }
                            >
                              {<Amount value={result.delta_profit} />}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {<Amount value={result.cvar_95} />}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {formatPct(result.prob_loss)}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  ) : (
                    <p className="text-sm text-subtle">
                      Baseline simulation. Select stress tests and simulate
                      again to compare downside.
                    </p>
                  )}
                </CardContent>
              </Card>
            }
          />
        </>
      ) : (
        !simulation.isPending &&
        !simulation.error && (
          <EmptyState
            title="Ready to measure downside"
            description="Simulate the selected plan to see the profit distribution and risk contributions."
          />
        )
      )}
      {matchesPlan && !matches && simulation.data && (
        <p role="status" className="text-sm text-subtle">
          Stress selection changed. Simulate again to update the results.
        </p>
      )}
    </div>
  );
}
