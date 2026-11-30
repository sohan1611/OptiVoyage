import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import { useEffect } from 'react';
import {
  animate,
  motion,
  useMotionValue,
  useReducedMotion,
  useTransform,
} from 'motion/react';
import type { PlanResponse } from '@/api/types';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { formatINR, formatNumber, formatPct } from '@/lib/format';

function Count({
  value,
  format,
}: {
  value: number;
  format: (value: number) => string;
}) {
  const reduce = useReducedMotion();
  const count = useMotionValue(reduce ? value : 0);
  const text = useTransform(count, format);
  useEffect(() => {
    const animation = animate(count, value, {
      duration: reduce ? 0 : 0.65,
      ease: 'easeOut',
    });
    return () => animation.stop();
  }, [count, value, reduce]);
  return (
    <>
      <span className="sr-only">{format(value)}</span>
      <motion.span aria-hidden="true">{text}</motion.span>
    </>
  );
}
const titles = [
  'Budget used',
  'Expected profit',
  'Expected ROI',
  'Expected sell-through',
  'Expected unsold cost',
  'Lines',
];
export function PlanKpis({
  plan,
  loading,
}: {
  plan?: PlanResponse;
  loading: boolean;
}) {
  const metrics = plan?.metrics;
  const values = metrics
    ? [
        metrics.spend,
        metrics.expected_profit,
        metrics.expected_roi,
        metrics.expected_sell_through,
        metrics.expected_unsold_cost,
        metrics.lines,
      ]
    : [];
  const formats = [
    formatINR,
    formatINR,
    formatPct,
    formatPct,
    formatINR,
    formatNumber,
  ];
  return (
    <div
      className="mb-6 grid min-w-0 gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6"
      aria-label="Plan KPIs"
      aria-busy={loading}
    >
      {titles.map((title, index) => (
        <Card
          key={title}
          className="min-h-[175px] min-w-0 p-5"
          role="region"
          aria-label={title}
        >
          <h2 className="text-xs font-medium text-subtle">
            <GlossaryLabel label={title} />
          </h2>
          {loading || !metrics ? (
            <Skeleton className="mt-3 h-9 w-3/4" />
          ) : (
            <>
              <p className="mt-3 font-display text-2xl font-bold tabular-nums">
                {values[index] == null ? (
                  <span title="Undefined when nothing is bought">—</span>
                ) : formats[index] === formatINR ? (
                  <Amount value={values[index]}>
                    <Count value={values[index]} format={formatINR} />
                  </Amount>
                ) : (
                  <Count value={values[index]} format={formats[index]!} />
                )}
              </p>
              {index === 0 && (
                <>
                  <p className="mt-2 text-xs text-subtle">
                    {formatPct(metrics.budget_utilization)} of{' '}
                    {<Amount value={metrics.budget} />}
                  </p>
                  <div
                    role="progressbar"
                    aria-label="Budget utilization"
                    aria-valuenow={metrics.budget_utilization * 100}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    className="mt-3 h-1 overflow-hidden rounded-full bg-muted"
                  >
                    <div
                      className="h-full bg-primary"
                      style={{
                        width: formatPct(metrics.budget_utilization, 2),
                      }}
                    />
                  </div>
                </>
              )}
              {index === 5 && (
                <p className="mt-2 text-xs text-subtle">
                  {formatNumber(metrics.units_bought)} units bought
                </p>
              )}
            </>
          )}
        </Card>
      ))}
    </div>
  );
}
