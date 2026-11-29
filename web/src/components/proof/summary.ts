import type { BacktestReport, BacktestSummary, StrategyId } from '@/api/types';

export const strategyNames: Record<StrategyId, string> = {
  naive_last_year: 'Naive last year',
  proportional: 'Proportional',
  newsvendor_greedy: 'Newsvendor greedy',
  optivoyage: 'OptiVoyage',
  oracle: 'Oracle (hindsight, not deployable)',
};
/** Pairs identical seasons for an INR comparison against the newsvendor strategy. */
export function compareNewsvendor(report: BacktestReport) {
  const seasons = [...new Set(report.results.map((row) => row.season))];
  const paired = seasons.map((season) => {
    const optivoyage = report.results.find(
      (row) => row.season === season && row.strategy === 'optivoyage',
    );
    const newsvendor = report.results.find(
      (row) => row.season === season && row.strategy === 'newsvendor_greedy',
    );
    const profit =
      optivoyage && newsvendor
        ? optivoyage.realized_profit - newsvendor.realized_profit
        : null;
    const worst5Profit =
      optivoyage?.cvar_95 != null && newsvendor?.cvar_95 != null
        ? newsvendor.cvar_95 - optivoyage.cvar_95
        : null;
    return { season, profit, worst5Profit };
  });
  const compared = paired.filter((row) => row.profit !== null);
  return {
    paired,
    totalSeasons: seasons.length,
    comparedSeasons: compared.length,
    seasonsLed: compared.filter((row) => row.profit! > 0).length,
    totalDelta:
      compared.length && compared.length === seasons.length
        ? compared.reduce((sum, row) => sum + row.profit!, 0)
        : null,
  };
}

/** Averages the defined values; null when none are defined (ROI is undefined at zero spend). */
function meanDefined(values: readonly (number | null)[]) {
  const defined = values.filter((value): value is number => value !== null);
  return defined.length
    ? defined.reduce((sum, value) => sum + value, 0) / defined.length
    : null;
}

export const seasonName = (season: string) =>
  season.replaceAll('_', ' ').replace(/^\w/, (letter) => letter.toUpperCase());

/** Summarizes equal-budget seasonal results, averaging worst-5% profit in INR across seasons with CVaR. Oracle shares require a positive oracle total. */
export function summarizeBacktest(report: BacktestReport): (Omit<
  BacktestSummary,
  'share_of_oracle'
> & {
  share_of_oracle: number | null;
  mean_worst5_profit: number | null;
})[] {
  const strategies = [...new Set(report.results.map((row) => row.strategy))];
  const oracle = report.results
    .filter((row) => row.strategy === 'oracle')
    .reduce((sum, row) => sum + row.realized_profit, 0);
  return strategies.map((strategy) => {
    const rows = report.results.filter((row) => row.strategy === strategy);
    const profit = rows.reduce((sum, row) => sum + row.realized_profit, 0);
    const worst5Profits = rows.flatMap((row) =>
      row.cvar_95 === null ? [] : [-row.cvar_95],
    );
    return {
      strategy,
      total_realized_profit: profit,
      mean_roi: meanDefined(rows.map((row) => row.realized_roi)),
      mean_sell_through:
        rows.reduce((sum, row) => sum + row.sell_through, 0) / rows.length,
      worst_season_profit: Math.min(...rows.map((row) => row.realized_profit)),
      share_of_oracle: oracle > 0 ? profit / oracle : null,
      mean_worst5_profit: worst5Profits.length
        ? worst5Profits.reduce((sum, value) => sum + value, 0) /
          worst5Profits.length
        : null,
    };
  });
}
