import { expectedUnsoldCostLabel, tailLossLabel } from '@/lib/glossary';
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
import { MetricStrip } from '@/components/ui/metric-strip';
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
  stressResults,
}: {
  report: RiskReport;
  plan: PlanResponse;
  stressResults: ReactNode;
}) {
  const { resolvedTheme } = useTheme();
  const colors = demandColors(resolvedTheme);
  const metric = (label: string, value: ReactNode, detail?: ReactNode) => ({
    label,
    term: <GlossaryLabel label={label} />,
    value: <span className="tabular-nums">{value}</span>,
    detail,
  });
  const primary = [
    metric('Expected profit', <Amount value={report.expected_profit} />, 'INR'),
    metric(
      tailLossLabel,
      <Amount value={report.cvar_95} />,
      'Worst 5% average loss',
    ),
    metric(
      'P(loss)',
      <span className={report.prob_loss > 0 ? 'text-destructive' : undefined}>
        {formatPct(report.prob_loss)}
      </span>,
      'Simulated',
    ),
    metric('Scenarios', formatNumber(report.n_scenarios), 'Baseline sample'),
  ];
  const secondary = [
    metric('σ · Profit volatility', <Amount value={report.std} />),
    metric('VaR₉₅', <Amount value={report.var_95} />),
    metric('Sell-through', formatPct(report.expected_sell_through)),
    metric(
      expectedUnsoldCostLabel,
      <Amount value={report.expected_unsold_cost} />,
    ),
    metric(
      'Lost sales',
      formatNumber(report.expected_lost_sales_units) + ' units',
    ),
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
    <div className="space-y-8">
      <MetricStrip
        label="Risk summary"
        metrics={primary}
        className="lg:grid-cols-4 [&>section>div:nth-child(2)]:text-3xl"
      />
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-2">
        <Card appearance="section" className="overflow-hidden">
          <CardHeader>
            <CardTitle>P&L distribution</CardTitle>
            <p className="text-xs text-subtle">
              {formatNumber(report.n_scenarios)} baseline scenarios · VaR is the
              95% loss threshold; CVaR is the worst 5% average loss. Positive
              values mean a loss; negative values mean a profit even in the
              tail.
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
                  ', ' +
                  tailLossLabel +
                  ' ' +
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

        <div className="min-w-0 lg:border-l lg:pl-5">{stressResults}</div>
      </div>
      <MetricStrip
        label="Risk detail"
        metrics={secondary}
        className="lg:grid-cols-5"
      />
      <Card appearance="section">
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
                    ? 'border-l-2 border-warning py-1 pl-3'
                    : 'border-l py-1 pl-3'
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
      <Card appearance="section" className="overflow-hidden">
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
      <Card appearance="section" className="overflow-hidden">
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
