import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { BacktestReport } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import {
  buildNewsvendorScatterOption,
  buildStrategyBarsOption,
} from '@/components/charts/operations-options';
import { Card } from '@/components/ui/card';
import { formatNumber, formatPct } from '@/lib/format';
import {
  compareNewsvendor,
  seasonName,
  strategyNames,
  summarizeBacktest,
} from './summary';

export function ProofResults({ report }: { report: BacktestReport }) {
  const rows = summarizeBacktest(report);
  const comparison = compareNewsvendor(report);
  return (
    <div className="space-y-5">
      <Card className="min-w-0 p-5">
        <h2 className="font-display text-xl font-bold">
          Realized profit by season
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
          height={400}
          ariaLabel="Strategy profit comparison"
          summary="Grouped seasonal realized profits compare each strategy with an oracle that knows future demand."
          option={buildStrategyBarsOption(report)}
        />
      </Card>
      <Card className="min-w-0 p-5">
        <h2 className="mb-4 font-display text-xl font-bold">
          Strategy summary
        </h2>
        <div className="overflow-x-auto">
          <table
            aria-label="Strategy summary"
            className="w-full text-left text-sm"
          >
            <thead>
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
      <Card className="min-w-0 p-5">
        <h2 className="font-display text-xl font-bold">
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
      <Card className="min-w-0 p-5">
        <h2 className="font-display text-xl font-bold">
          The two sides of inventory risk
        </h2>
        <p className="mt-2 text-sm text-subtle">
          Overbuying leaves unsold cost; underbuying loses sales. Each dot
          represents one season.
        </p>
        <EChart
          height={360}
          ariaLabel="Unsold cost versus lost sales"
          summary="Compare excess inventory cost with missed sales; closer to the lower left is better."
          option={buildNewsvendorScatterOption(report)}
        />
      </Card>
    </div>
  );
}
