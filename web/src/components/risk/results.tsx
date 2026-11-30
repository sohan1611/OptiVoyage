import { Amount } from '@/components/ui/amount';
import type { ReactNode } from 'react';
import { GlossaryLabel } from '@/components/ui/glossary';
import { EmptyState } from '@/components/ui/empty-state';
import { useTheme } from '@/app/theme-context';
import type { PlanResponse, RiskReport } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import {
  buildRiskContributionsOption,
  buildRiskDistributionOption,
} from '@/components/charts/analysis-options';
import { demandColors } from '@/components/charts/theme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatINRWithExact, formatNumber, formatPct } from '@/lib/format';

export function RiskResults({
  report,
  plan,
}: {
  report: RiskReport;
  plan: PlanResponse;
}) {
  const { resolvedTheme } = useTheme();
  const colors = demandColors(resolvedTheme);
  const kpis: [string, ReactNode][] = [
    ['Expected profit', <Amount value={report.expected_profit} />],
    ['σ · Profit volatility', <Amount value={report.std} />],
    ['VaR₉₅', <Amount value={report.var_95} />],
    ['CVaR₉₅', <Amount value={report.cvar_95} />],
    ['P(loss)', formatPct(report.prob_loss)],
    ['Sell-through', formatPct(report.expected_sell_through)],
    ['Unsold cost', <Amount value={report.expected_unsold_cost} />],
    ['Lost sales', formatNumber(report.expected_lost_sales_units) + ' units'],
  ];
  const concentration = [
    [
      'Largest destination share',
      report.largest_destination_spend_share,
      plan.request.max_destination_share,
    ],
    [
      'Largest supplier share',
      report.largest_supplier_spend_share,
      plan.request.max_supplier_share,
    ],
  ] as const;
  return (
    <div className="space-y-5">
      <dl className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-4">
        {kpis.map(([label, value]) => (
          <Card key={label} className="p-4" role="region" aria-label={label}>
            <dt className="text-xs text-subtle">
              <GlossaryLabel label={label} />
            </dt>
            <dd className="mt-2 font-display text-xl font-semibold tabular-nums">
              {value}
            </dd>
          </Card>
        ))}
      </dl>
      <Card className="p-5">
        <CardTitle>Spend concentration</CardTitle>
        <p className="mt-2 text-sm text-subtle">
          Concentration is a share of actual spend. Plan caps apply to the
          maximum budget.
        </p>
        <dl className="mt-3 grid gap-3 sm:grid-cols-2">
          {concentration.map(([label, share, cap]) => {
            const above = share > cap;
            return (
              <div
                key={label}
                className={
                  above
                    ? 'rounded-md border border-warning/30 bg-warning/10 p-3'
                    : 'rounded-md border p-3'
                }
              >
                <dt className="text-sm font-medium">{label}</dt>
                <dd className="mt-1 text-lg font-semibold">
                  {formatPct(share)}
                </dd>
                <dd className="text-sm text-subtle">
                  Plan cap {formatPct(cap)}
                </dd>
                {above && (
                  <dd className="text-sm font-medium text-warning">
                    Share of spend above the plan cap percentage
                  </dd>
                )}
              </div>
            );
          })}
        </dl>
      </Card>
      <Card className="min-w-0 overflow-hidden">
        <CardHeader>
          <CardTitle>P&L distribution</CardTitle>
          <p className="text-xs text-subtle">
            {formatNumber(report.n_scenarios)} baseline scenarios · VaR is the
            95% loss threshold; CVaR is the worst 5% average loss. Positive
            values mean a loss; negative values mean a profit even in the tail.
          </p>
        </CardHeader>
        <CardContent>
          {report.histogram.length ? (
            <EChart
              option={buildRiskDistributionOption(report, colors)}
              height={360}
              ariaLabel="P&L distribution with VaR 95, shaded CVaR tail and expected profit"
              summary={
                'Across ' +
                formatNumber(report.n_scenarios) +
                ' scenarios, expected profit ' +
                formatINRWithExact(report.expected_profit) +
                ', VaR ' +
                formatINRWithExact(report.var_95) +
                ', CVaR ' +
                formatINRWithExact(report.cvar_95) +
                ', probability of loss ' +
                formatPct(report.prob_loss) +
                '.'
              }
            />
          ) : (
            <EmptyState
              title="No data available"
              description="No scenario distribution is available for this plan. Choose a plan with buy lines and run the simulation again."
            />
          )}
          <p className="mt-3 text-xs text-subtle">
            Expected unsold inventory:{' '}
            {formatNumber(report.expected_unsold_units)} units.
          </p>
        </CardContent>
      </Card>
      <Card className="min-w-0 overflow-hidden">
        <CardHeader>
          <CardTitle>Risk contributions</CardTitle>
          <p className="text-xs text-subtle">
            Top 15 inventory lines by loss contribution. Negative contributions
            offset portfolio loss.
          </p>
        </CardHeader>
        <CardContent>
          {report.contributions.length ? (
            <EChart
              option={buildRiskContributionsOption(report, plan, colors)}
              height={Math.max(
                260,
                Math.min(15, report.contributions.length) * 30 + 60,
              )}
              ariaLabel="Top 15 lines by CVaR contribution"
              summary={report.contributions
                .slice()
                .sort((a, b) => b.cvar_contribution - a.cvar_contribution)
                .slice(0, 15)
                .map(
                  (item) =>
                    (plan.lines.find((line) => line.line_id === item.line_id)
                      ?.product_name ?? item.line_id) +
                    ': CVaR contribution ' +
                    formatINRWithExact(item.cvar_contribution) +
                    '.',
                )
                .join(' ')}
            />
          ) : (
            <EmptyState
              title="No data available"
              description="No line risk contributions are available. Simulate a plan with buy lines to see their contribution."
            />
          )}
        </CardContent>
      </Card>
      <Card className="min-w-0 overflow-hidden">
        <CardHeader>
          <CardTitle>Risk by destination</CardTitle>
        </CardHeader>
        <CardContent>
          {report.by_destination.length ? (
            <Table aria-label="Risk by destination">
              <TableHeader>
                <TableRow>
                  {[
                    'Destination',
                    'Spend',
                    'Expected profit',
                    'CVaR contribution',
                  ].map((label) => (
                    <TableHead key={label} scope="col">
                      <GlossaryLabel label={label} />
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {report.by_destination.map((row) => (
                  <TableRow key={row.destination_id}>
                    <TableCell>
                      {plan.lines.find(
                        (line) => line.destination_id === row.destination_id,
                      )?.destination_name ?? row.destination_id}
                    </TableCell>
                    <TableCell>{<Amount value={row.spend} />}</TableCell>
                    <TableCell>
                      {<Amount value={row.expected_profit} />}
                    </TableCell>
                    <TableCell>
                      {<Amount value={row.cvar_contribution} />}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState
              title="No data available"
              description="No destination exposure is available. Choose a plan with buy lines and run the simulation again."
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
