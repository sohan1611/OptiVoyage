import { tailLossLabel } from '@/lib/glossary';
import type { BacktestReport } from '@/api/types';
import { Button } from '@/components/ui/button';
import { downloadCsv, encodeCsv, type CsvCell } from '@/lib/csv';
import { downloadSnapshot } from '@/lib/download';
import { formatExactINR, formatNumber } from '@/lib/format';
import { simulationLabel } from '@/lib/provenance';
import { seasonName, strategyNames } from './summary';

/** Keeps report parameters in the header and one unformatted INR result row per strategy and season. */
function backtestCsv(report: BacktestReport) {
  const {
    budget,
    seed,
    decision_lead_weeks,
    seasons,
    strategies,
    risk_aversion,
  } = report.request;
  const rows: CsvCell[][] = [
    ['Simulation', simulationLabel()],
    ['Budget (INR)', budget],
    ['Seed', seed],
    ['Decision lead (weeks)', decision_lead_weeks],
    ['Seasons', ...seasons],
    ['Strategies', ...strategies],
    ['Risk aversion', risk_aversion],
    ['Generated at', report.generated_at],
    [],
    [
      'Strategy',
      'Season',
      'Spend (INR)',
      'Realized profit (INR)',
      'Realized ROI (fraction)',
      'Sell-through (fraction)',
      'Unsold units',
      'Realized unsold inventory cost (INR)',
      'Lost sales units',
      tailLossLabel + ' (INR)',
    ],
    ...report.results.map((row) => [
      row.strategy,
      row.season,
      row.spend,
      row.realized_profit,
      row.realized_roi ?? '',
      row.sell_through,
      row.unsold_units,
      row.unsold_cost,
      row.lost_sales_units,
      row.cvar_95 ?? '',
    ]),
  ];
  return encodeCsv(rows);
}

export function ProofDownloads({ report }: { report: BacktestReport }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        variant="outline"
        onClick={() =>
          downloadSnapshot('optivoyage-backtest-report.json', report)
        }
      >
        Download report (JSON)
      </Button>
      <Button
        variant="outline"
        onClick={() =>
          downloadCsv('optivoyage-backtest-results.csv', backtestCsv(report))
        }
      >
        Download results (CSV)
      </Button>
    </div>
  );
}

export function ProofMethodology({ report }: { report: BacktestReport }) {
  const {
    budget,
    seed,
    decision_lead_weeks,
    seasons,
    strategies,
    risk_aversion,
  } = report.request;
  const parameters = [
    ['Simulation', simulationLabel()],
    ['Budget per strategy and season', formatExactINR(budget)],
    ['Seed', formatNumber(seed)],
    ['Decision lead', `${formatNumber(decision_lead_weeks)} weeks`],
    ['Seasons', seasons.map(seasonName).join(', ')],
    [
      'Strategies',
      strategies.map((strategy) => strategyNames[strategy]).join(', '),
    ],
    ['Risk aversion', formatNumber(risk_aversion, 2)],
    ['Generated at', report.generated_at],
  ];
  return (
    <details className="mt-5 border-t pt-4 text-sm">
      <summary className="cursor-pointer font-semibold">Methodology</summary>
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        {parameters.map(([label, value]) => (
          <div key={label}>
            <dt className="font-medium">{label}</dt>
            <dd className="text-subtle">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-subtle">
        Share of oracle divides a strategy’s total realized profit by the sum of
        oracle profit across seasons. The share is available when that oracle
        total is positive. The oracle sees realized demand in hindsight and
        cannot be deployed.
      </p>
      <p className="mt-2 text-subtle">
        Seasonal worst-5% profit is the negative of CVaR₉₅ loss, the average of
        the worst 5% of simulated losses. The strategy summary averages the
        seasonal values that are available.
      </p>
    </details>
  );
}
