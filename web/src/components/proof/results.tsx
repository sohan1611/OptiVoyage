import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { BacktestReport } from '@/api/types';
import { useTheme } from '@/app/theme-context';
import { demandColors } from '@/components/charts/theme';
import { EChart } from '@/components/charts/EChart';
import {
  buildNewsvendorScatterOption,
  buildStrategyBarsOption,
} from '@/components/charts/operations-options';
import { Card } from '@/components/ui/card';
import {
  formatINR,
  formatINRWithExact,
  formatNumber,
  formatPct,
} from '@/lib/format';
import {
  compareNewsvendor,
  seasonName,
  strategyNames,
  summarizeBacktest,
} from './summary';

export function ProofResults({ report }: { report: BacktestReport }) {
  const { resolvedTheme } = useTheme();
  const colors = demandColors(resolvedTheme);
  const rows = summarizeBacktest(report);
  const comparison = compareNewsvendor(report);
  const ours = rows.find((row) => row.strategy === 'optivoyage');
  const seasons = [...new Set(report.results.map((row) => row.season))];
  return (
    <div className="space-y-8">
      <section
        aria-label="Decision note"
        className="rounded-md bg-coral-tint px-5 py-4"
      >
        <p className="text-xs font-medium tracking-wide text-accent-text uppercase">
          Decision note
        </p>
        <p className="mt-1 font-editorial text-2xl leading-snug">
          Compare equal-budget strategies against realized demand.
        </p>
        <p className="mt-1 text-sm text-subtle">
          {formatNumber(seasons.length)} seasonal decisions · decided{' '}
          {formatNumber(report.request.decision_lead_weeks)} weeks ahead ·
          simulated market
        </p>
      </section>
      <div className="grid min-w-0 gap-y-8 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <section className="min-w-0 lg:pr-8">
          <h2 className="text-lg font-semibold tracking-tight">
            Realized profit by strategy
          </h2>
          <p className="mt-2 text-sm text-subtle">
            Simulated market · {<Amount value={report.request.budget} />} budget
            per strategy and season · Seed {formatNumber(report.request.seed)} ·
            Decision lead {formatNumber(report.request.decision_lead_weeks)}{' '}
            weeks. Decisions use the information available at the time.
          </p>
          <p className="mt-2 text-sm text-subtle" aria-label="Seasons used">
            Seasons used:{' '}
            {[...new Set(report.results.map((row) => row.season))]
              .map(seasonName)
              .join(', ')}
            .
          </p>
          <EChart
            height={280}
            ariaLabel="Total realized profit by strategy"
            summary={rows
              .map(
                (row) =>
                  strategyNames[row.strategy] +
                  ': ' +
                  formatINRWithExact(row.total_realized_profit),
              )
              .join('; ')}
            option={{
              grid: {
                left: 8,
                right: 22,
                top: 12,
                bottom: 42,
                containLabel: true,
              },
              xAxis: {
                type: 'value',
                name: 'Realized profit (INR)',
                nameLocation: 'middle',
                nameGap: 28,
                axisLabel: { formatter: (value: number) => formatINR(value) },
              },
              yAxis: {
                type: 'category',
                inverse: true,
                data: rows.map((row) => strategyNames[row.strategy]),
                axisLabel: { width: 104, overflow: 'truncate' },
              },
              tooltip: {
                trigger: 'axis',
                valueFormatter: (value) =>
                  formatINRWithExact(typeof value === 'number' ? value : null),
              },
              series: [
                {
                  name: 'Realized profit (INR)',
                  type: 'bar',
                  data: rows.map((row) => ({
                    value: row.total_realized_profit,
                    itemStyle: {
                      color:
                        row.strategy === 'optivoyage'
                          ? colors.coral
                          : colors.blue,
                      borderRadius: 3,
                    },
                  })),
                },
              ],
            }}
          />
        </section>
        <section
          aria-label="Benchmark context"
          className="min-w-0 border-t pt-6 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-8"
        >
          <h2 className="text-lg font-semibold tracking-tight">
            Benchmark context
          </h2>
          <p className="mt-4 text-4xl leading-none font-semibold">
            {ours?.share_of_oracle == null
              ? 'Unavailable'
              : formatPct(ours.share_of_oracle)}
          </p>
          <p className="mt-2 text-sm text-subtle">
            OptiVoyage share of the hindsight (oracle) profit
          </p>
          <p className="mt-4 text-sm">
            {formatNumber(comparison.seasonsLed)} of{' '}
            {formatNumber(comparison.totalSeasons)} seasons led over newsvendor
          </p>
          {ours?.mean_worst5_profit != null && (
            <p className="mt-2 text-sm text-subtle">
              Worst-5% average profit:{' '}
              <Amount value={ours.mean_worst5_profit} />
            </p>
          )}
        </section>
      </div>
      <Card appearance="section">
        <h2 className="mb-4 text-lg font-semibold tracking-tight">
          Strategy summary
        </h2>
        <div className="overflow-x-auto">
          <table
            aria-label="Strategy summary"
            className="w-full text-left text-sm tabular-nums"
          >
            <thead className="bg-linen">
              <tr className="border-b text-subtle">
                {[
                  'Strategy',
                  'Total profit',
                  'Mean ROI',
                  'Mean sell-through',
                  'Worst season',
                  'Share of oracle',
                  'Worst-5% avg profit',
                ].map((label) => (
                  <th key={label} className="p-3 whitespace-nowrap">
                    <GlossaryLabel label={label} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr
                  key={row.strategy}
                  className={
                    row.strategy === 'optivoyage'
                      ? 'border-b bg-coral-tint font-semibold'
                      : 'border-b'
                  }
                >
                  <th scope="row" className="p-3">
                    <GlossaryLabel label={strategyNames[row.strategy]} />
                  </th>
                  <td className="p-3 whitespace-nowrap">
                    {<Amount value={row.total_realized_profit} />}
                  </td>
                  <td className="p-3">{formatPct(row.mean_roi)}</td>
                  <td className="p-3">{formatPct(row.mean_sell_through)}</td>
                  <td className="p-3 whitespace-nowrap">
                    {<Amount value={row.worst_season_profit} />}
                    <span className="block text-xs text-subtle">
                      {seasonName(
                        report.results.find(
                          (result) =>
                            result.strategy === row.strategy &&
                            result.realized_profit === row.worst_season_profit,
                        )?.season ?? '',
                      )}
                    </span>
                  </td>
                  <td className="p-3">
                    {row.share_of_oracle === null
                      ? 'Unavailable'
                      : formatPct(row.share_of_oracle)}
                  </td>
                  <td className="p-3 whitespace-nowrap">
                    {row.mean_worst5_profit === null ? (
                      'Unavailable'
                    ) : (
                      <Amount value={row.mean_worst5_profit} />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-subtle">
          The oracle is a hindsight upper bound. Worst-5% profit averages the
          lowest simulated profits for each season.
        </p>
      </Card>
      <Card appearance="section">
        <h2 className="mb-3 text-lg font-semibold">
          Realized profit by season
        </h2>
        <EChart
          height={400}
          ariaLabel="Strategy profit comparison"
          summary="Grouped seasonal realized profits compare each strategy with an oracle that knows future demand."
          option={buildStrategyBarsOption(report)}
        />
      </Card>
      <Card appearance="section">
        <h2 className="text-lg font-semibold tracking-tight">
          OptiVoyage minus newsvendor greedy
        </h2>
        <dl className="my-4 grid gap-4 sm:grid-cols-2">
          <div>
            <dt className="text-sm text-subtle">
              Total profit difference (INR)
            </dt>
            <dd className="font-mono">
              {comparison.totalDelta === null ? (
                'Unavailable'
              ) : (
                <Amount
                  value={comparison.totalDelta}
                  options={{
                    compact: false,
                    decimals: 2,
                  }}
                  signed
                />
              )}
            </dd>
          </div>
          <div>
            <dt className="text-sm text-subtle">Seasons led</dt>
            <dd>
              {formatNumber(comparison.seasonsLed)} of{' '}
              {formatNumber(comparison.totalSeasons)}
              {comparison.comparedSeasons !== comparison.totalSeasons &&
                ` (${formatNumber(comparison.comparedSeasons)} comparable)`}
            </dd>
          </div>
        </dl>
        <div className="overflow-x-auto">
          <table
            aria-label="Seasonal newsvendor comparison"
            className="w-full text-left text-sm tabular-nums"
          >
            <thead>
              <tr className="border-b">
                <th className="p-2" scope="col">
                  Season
                </th>
                <th className="p-2" scope="col">
                  Profit difference (INR)
                </th>
                <th className="p-2" scope="col">
                  <GlossaryLabel label="Worst-5% average-profit difference (INR)" />
                </th>
              </tr>
            </thead>
            <tbody>
              {comparison.paired.map(({ season, profit, worst5Profit }) => (
                <tr key={season} className="border-b">
                  <th className="p-2 font-medium" scope="row">
                    {seasonName(season)}
                  </th>
                  <td className="p-2 whitespace-nowrap">
                    {profit === null ? (
                      'Unavailable'
                    ) : (
                      <Amount
                        value={profit}
                        options={{
                          compact: false,
                          decimals: 2,
                        }}
                        signed
                      />
                    )}
                  </td>
                  <td className="p-2 whitespace-nowrap">
                    {worst5Profit === null ? (
                      'Unavailable'
                    ) : (
                      <Amount
                        value={worst5Profit}
                        options={{
                          compact: false,
                          decimals: 2,
                        }}
                        signed
                      />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card appearance="section">
        <h2 className="text-lg font-semibold tracking-tight">
          The two sides of inventory risk
        </h2>
        <p className="mt-2 text-sm text-subtle">
          Overbuying leaves realized unsold inventory cost, while underbuying
          loses sales. Each dot represents one season.
        </p>
        <EChart
          height={360}
          ariaLabel="Realized unsold inventory cost versus lost sales"
          summary="Compare excess inventory cost with missed sales; closer to the lower left is better."
          option={buildNewsvendorScatterOption(report)}
        />
      </Card>
    </div>
  );
}
