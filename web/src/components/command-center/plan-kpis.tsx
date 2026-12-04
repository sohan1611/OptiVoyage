import { SolverBadge } from '@/components/plan/solver-badge';
import { expectedUnsoldCostLabel } from '@/lib/glossary';
import type { ReactNode } from 'react';
import type { PlanResponse } from '@/api/types';
import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import { Skeleton } from '@/components/ui/skeleton';
import { formatNumber, formatPct } from '@/lib/format';

function Metric({ children }: { children: ReactNode }) {
  return (
    <p className="text-2xl leading-tight font-semibold break-words sm:text-3xl">
      {children}
    </p>
  );
}

const tileClass = 'min-w-0 space-y-1.5 px-3 py-3 sm:px-5';

export function PlanKpis({
  plan,
  loading,
}: {
  plan?: PlanResponse;
  loading: boolean;
}) {
  const metrics = !loading ? plan?.metrics : undefined;
  const utilization =
    metrics && Math.min(1, Math.max(0, metrics.budget_utilization));
  const hotels =
    plan?.lines.filter((line) => line.kind === 'hotel_room').length ?? 0;
  const flights =
    plan?.lines.filter((line) => line.kind === 'flight_block').length ?? 0;
  return (
    <div>
      <div
        className="grid min-w-0 grid-cols-2 border-y lg:grid-cols-4 [&>section:nth-child(-n+2)]:border-b lg:[&>section:nth-child(-n+2)]:border-b-0 lg:[&>section:nth-child(2)]:border-r [&>section:nth-child(odd)]:border-r"
        data-guided-demo="plan-summary"
        aria-label="Plan KPIs"
        aria-busy={loading}
      >
        <section aria-label="Planned spend" className={tileClass}>
          <h2 className="text-sm font-medium text-subtle">Planned spend</h2>
          {metrics ? (
            <>
              <Metric>
                <Amount value={metrics.spend} />
              </Metric>
              <p className="text-xs text-subtle">
                {formatPct(metrics.budget_utilization)} of{' '}
                <Amount value={metrics.budget} />
              </p>
            </>
          ) : (
            <Skeleton className="h-8 w-24" />
          )}
          <div
            role="progressbar"
            aria-label="Budget utilization"
            aria-valuenow={
              utilization === undefined ? undefined : utilization * 100
            }
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-1 max-w-32 overflow-hidden rounded-sm bg-line"
          >
            <div
              className="h-full bg-champagne"
              style={{ width: formatPct(utilization ?? 0, 2) }}
            />
          </div>
        </section>
        <section aria-label="Expected profit" className={tileClass}>
          <h2 className="text-sm font-medium text-subtle">Expected profit</h2>
          {metrics ? (
            <>
              <Metric>
                <Amount value={metrics.expected_profit} />
              </Metric>
              <div
                role="region"
                aria-label="Expected ROI"
                className="text-xs text-subtle"
              >
                <GlossaryLabel label="Expected ROI" />{' '}
                {metrics.expected_roi == null ? (
                  <span title="Undefined when nothing is bought">—</span>
                ) : (
                  formatPct(metrics.expected_roi)
                )}
              </div>
            </>
          ) : (
            <Skeleton className="h-8 w-24" />
          )}
        </section>
        <section aria-label="Expected sell-through" className={tileClass}>
          <h2 className="text-sm font-medium text-subtle">
            <GlossaryLabel label="Sell-through" />
          </h2>
          {metrics ? (
            <>
              <Metric>{formatPct(metrics.expected_sell_through)}</Metric>
              <div
                role="region"
                aria-label={expectedUnsoldCostLabel}
                className="text-xs text-subtle"
              >
                <GlossaryLabel label={expectedUnsoldCostLabel} />{' '}
                <Amount value={metrics.expected_unsold_cost} />
              </div>
            </>
          ) : (
            <Skeleton className="h-8 w-24" />
          )}
        </section>
        <section aria-label="Planned lines" className={tileClass}>
          <h2 className="text-sm font-medium text-subtle">Planned lines</h2>
          {metrics ? (
            <>
              <Metric>{formatNumber(metrics.lines)}</Metric>
              <p className="text-xs text-subtle">
                {formatNumber(hotels)} hotels · {formatNumber(flights)} flights
              </p>
              <p className="text-xs text-subtle">
                {formatNumber(metrics.units_bought)} units planned
              </p>
            </>
          ) : (
            <Skeleton className="h-8 w-24" />
          )}
        </section>
      </div>
      {metrics && plan && (
        <div
          role="group"
          aria-label="Plan method and solver"
          className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2 px-3 text-xs text-subtle sm:px-5"
        >
          <span>
            {metrics.method === 'greedy_lagrangian'
              ? 'Fast · Greedy Lagrangian'
              : 'Exact · MILP CVaR'}
          </span>
          <SolverBadge solver={plan.solver} />
          <span>Solve time {formatNumber(metrics.solve_ms)} ms</span>
        </div>
      )}
    </div>
  );
}
