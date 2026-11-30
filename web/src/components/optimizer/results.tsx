import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { PlanResponse } from '@/api/types';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { formatPct } from '@/lib/format';

export function RiskUnavailable({
  reason = 'Available after exact optimization',
}: {
  reason?: string;
}) {
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            aria-label={reason}
            className="cursor-help border-b border-dotted text-subtle"
          >
            —
          </button>
        </TooltipTrigger>
        <TooltipContent>{reason}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
export function OptimizerKpis({
  plan,
  loading,
}: {
  plan: PlanResponse | undefined;
  loading: boolean;
}) {
  const metrics = plan?.metrics;
  const values = [
    ['Spend / budget', metrics ? <Amount value={metrics.spend} /> : '—'],
    [
      'Expected profit',
      metrics ? <Amount value={metrics.expected_profit} /> : '—',
    ],
    ['Expected ROI', metrics ? formatPct(metrics.expected_roi) : '—'],
    ['Sell-through', metrics ? formatPct(metrics.expected_sell_through) : '—'],
    [
      'CVaR₉₅',
      metrics?.cvar_95 != null ? <Amount value={metrics.cvar_95} /> : null,
    ],
    [
      'P(loss)',
      metrics?.prob_loss != null ? formatPct(metrics.prob_loss) : null,
    ],
  ] as const;
  return (
    <div
      className="grid min-w-0 gap-3 sm:grid-cols-2 2xl:grid-cols-3"
      aria-label="Optimizer KPIs"
      aria-busy={loading}
    >
      {values.map(([label, value], index) => (
        <Card
          key={label}
          role="region"
          aria-label={label ?? ''}
          className="min-h-[124px] min-w-0 p-4"
        >
          <h2 className="text-xs font-medium text-subtle">
            <GlossaryLabel label={label ?? ''} />
          </h2>
          {loading ? (
            <Skeleton className="optimizer-shimmer mt-3 h-8 w-3/4" />
          ) : (
            <div className="mt-3 font-display text-xl font-bold tabular-nums">
              {value ?? <RiskUnavailable />}
            </div>
          )}
          {index === 4 && (
            <p className="mt-2 text-xs text-subtle">
              Worst 5% average loss. Negative means tail profit.
            </p>
          )}
          {index === 0 && metrics && (
            <p className="mt-2 text-xs text-subtle">
              of {<Amount value={metrics.budget} />} ·{' '}
              {formatPct(metrics.budget_utilization)}
            </p>
          )}
        </Card>
      ))}
    </div>
  );
}
export function PlanDelta({
  plan,
  baseline,
}: {
  plan: PlanResponse;
  baseline: PlanResponse;
}) {
  const cvar = plan.metrics.cvar_95;
  const previousCvar = baseline.metrics.cvar_95;
  return (
    <Card
      role="region"
      aria-label="Exact plan changes"
      className="border-success/30 bg-success-tint p-4"
    >
      <p className="mb-3 text-xs font-medium text-subtle">
        Compared with the fast estimate at the same settings
      </p>
      <dl className="flex flex-wrap gap-x-8 gap-y-4 text-sm">
        <div>
          <dt className="text-subtle">Profit Δ</dt>
          <dd className="mt-1 font-mono">
            {
              <Amount
                value={
                  plan.metrics.expected_profit -
                  baseline.metrics.expected_profit
                }
                signed
              />
            }
          </dd>
        </div>
        <div>
          <dt className="text-subtle">
            <GlossaryLabel label="CVaR Δ" />
          </dt>
          <dd className="mt-1 font-mono">
            {cvar != null && previousCvar != null ? (
              <Amount value={cvar - previousCvar} signed />
            ) : (
              <RiskUnavailable reason="The fast estimate has no CVaR baseline" />
            )}
          </dd>
        </div>
        <div>
          <dt className="text-subtle">P(loss)</dt>
          <dd className="mt-1 font-mono">
            {plan.metrics.prob_loss != null ? (
              formatPct(plan.metrics.prob_loss)
            ) : (
              <RiskUnavailable />
            )}
          </dd>
        </div>
      </dl>
    </Card>
  );
}
