import type { BacktestReport } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import {
  buildNewsvendorScatterOption,
  buildStrategyBarsOption,
} from '@/components/charts/operations-options';
import { Card } from '@/components/ui/card';
import { formatINR, formatPct } from '@/lib/format';
import { seasonName, strategyNames, summarizeBacktest } from './summary';

export function ProofResults({ report }: { report: BacktestReport }) {
  const rows = summarizeBacktest(report);
  return (
    <div className="space-y-5">
      <Card className="min-w-0 p-5">
        <h2 className="font-display text-xl font-bold">
          Realized profit by season
        </h2>
        <p className="mt-2 text-sm text-subtle">
          Equal maximum budget of {formatINR(report.request.budget)} per
          strategy and season. Results come from the simulated market, with
          point-in-time decisions using only information available then.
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
                    {label}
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
                    {strategyNames[row.strategy]}
                    {row.strategy === 'optivoyage' && (
                      <span className="ml-2 text-xs text-primary">
                        Recommended
                      </span>
                    )}
                  </th>
                  <td className="p-3 whitespace-nowrap">
                    {formatINR(row.total_realized_profit)}
                  </td>
                  <td className="p-3">{formatPct(row.mean_roi)}</td>
                  <td className="p-3">{formatPct(row.mean_sell_through)}</td>
                  <td className="p-3 whitespace-nowrap">
                    {formatINR(row.worst_season_profit)}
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
                    {row.mean_worst5_profit === null
                      ? 'Unavailable'
                      : formatINR(row.mean_worst5_profit)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-subtle">
          Oracle is a hindsight upper bound. Average profit in the worst 5% of
          simulated scenarios each season; higher is better.
        </p>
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
