import { tailLossLabel } from '@/lib/glossary';
import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { PlanResponse } from '@/api/types';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { MetricStrip } from '@/components/ui/metric-strip';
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
    [
      'Expected profit',
      metrics ? <Amount value={metrics.expected_profit} /> : '—',
    ],
    [
      tailLossLabel,
      metrics?.cvar_95 != null ? <Amount value={metrics.cvar_95} /> : null,
    ],
    ['Spend / budget', metrics ? <Amount value={metrics.spend} /> : '—'],
    ['Expected ROI', metrics ? formatPct(metrics.expected_roi) : '—'],
    ['Sell-through', metrics ? formatPct(metrics.expected_sell_through) : '—'],
    [
      'P(loss)',
      metrics?.prob_loss != null ? formatPct(metrics.prob_loss) : null,
    ],
  ] as const;
  return (
    <MetricStrip
      label="Optimizer KPIs"
      busy={loading}
      className="lg:grid-cols-3 lg:[&>section:nth-child(-n+3)]:border-b"
      metrics={values.map(([label, value]) => ({
        label,
        term: <GlossaryLabel label={label} />,
        value: loading ? (
          <Skeleton className="optimizer-shimmer h-8 w-3/4" />
        ) : (
          <span className="tabular-nums">{value ?? <RiskUnavailable />}</span>
        ),
        detail:
          label === tailLossLabel ? (
            'Worst 5% average loss. Negative means tail profit.'
          ) : label === 'Spend / budget' && metrics ? (
            <>
              of {<Amount value={metrics.budget} />} ·{' '}
              {formatPct(metrics.budget_utilization)}
            </>
          ) : undefined,
      }))}
    />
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
      className="rounded-md border bg-parchment p-4"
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
