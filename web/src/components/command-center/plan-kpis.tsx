import { useEffect, type ReactNode } from 'react';
import { Archive, TrendingUp } from 'lucide-react';
import {
  animate,
  motion,
  useMotionValue,
  useReducedMotion,
  useTransform,
} from 'motion/react';
import type { PlanResponse } from '@/api/types';
import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import { Skeleton } from '@/components/ui/skeleton';
import { formatINR, formatNumber, formatPct } from '@/lib/format';
import { cn } from '@/lib/utils';
import { kpiSeries } from './kpi-series';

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

function Money({ value }: { value: number | null | undefined }) {
  if (value == null)
    return <span title="Undefined when nothing is bought">—</span>;
  return (
    <Amount value={value}>
      <Count value={value} format={formatINR} />
    </Amount>
  );
}

function Tile({
  label,
  title,
  badge,
  className,
  children,
}: {
  label: string;
  title: string;
  badge?: ReactNode;
  className: string;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={label}
      className={cn(
        'flex min-h-[228px] min-w-0 flex-col rounded-[28px] p-6 shadow-soft',
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
        {badge}
      </div>
      {children}
    </section>
  );
}

const path = (points: readonly number[], width = 100, height = 40) =>
  points
    .map((value, index) => {
      const x = points.length > 1 ? (index / (points.length - 1)) * width : 0;
      const y = height - 4 - value * (height - 8);
      return `${index ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`;
    })
    .join(' ');

const barColors = [
  'bg-peach',
  'bg-coral-deep',
  'bg-coral',
  'bg-peach',
  'bg-coral-deep',
  'bg-amber',
];

export function PlanKpis({
  plan,
  loading,
}: {
  plan?: PlanResponse;
  loading: boolean;
}) {
  const metrics = !loading ? plan?.metrics : undefined;
  const series = kpiSeries(plan?.lines ?? []);
  const value = (node: ReactNode, className = 'text-[1.75rem]') =>
    metrics ? (
      <p
        className={cn(
          'font-display leading-none font-bold tabular-nums',
          className,
        )}
      >
        {node}
      </p>
    ) : (
      <Skeleton className="h-8 w-28" />
    );
  return (
    <div
      className="mb-8 grid min-w-0 gap-5 sm:grid-cols-2 xl:grid-cols-4"
      aria-label="Plan KPIs"
      aria-busy={loading}
    >
      <Tile
        label="Budget used"
        title="Budget Used"
        className="bg-lavender"
        badge={
          metrics && (
            <span className="rounded-full bg-card px-2.5 py-1 text-xs font-semibold tabular-nums">
              {formatPct(metrics.budget_utilization)}
            </span>
          )
        }
      >
        <svg
          viewBox="0 0 100 40"
          preserveAspectRatio="none"
          className="my-4 h-14 w-full"
          aria-hidden="true"
        >
          <path
            d={path(series.pace)}
            className="fill-none stroke-ink/25"
            strokeWidth="1.2"
          />
          <path
            d={path(series.spend)}
            className="fill-none stroke-coral-deep"
            strokeWidth="2"
            strokeLinecap="round"
          />
        </svg>
        <div className="mt-auto flex items-end justify-between gap-3">
          {value(<Money value={metrics?.spend} />)}
          {metrics && (
            <p className="text-sm text-subtle">
              of <Amount value={metrics.budget} />
            </p>
          )}
        </div>
        <div
          role="progressbar"
          aria-label="Budget utilization"
          aria-valuenow={metrics ? metrics.budget_utilization * 100 : undefined}
          aria-valuemin={0}
          aria-valuemax={100}
          className="mt-4 h-1.5 overflow-hidden rounded-full bg-card"
        >
          <div
            className="h-full rounded-full bg-coral-deep"
            style={{
              width: metrics ? formatPct(metrics.budget_utilization, 2) : 0,
            }}
          />
        </div>
      </Tile>

      <Tile
        label="Expected profit"
        title="Expected Profit"
        className="border bg-card"
        badge={
          <TrendingUp className="size-5 text-coral-deep" aria-hidden="true" />
        }
      >
        <div className="my-4 flex h-16 items-end gap-2" aria-hidden="true">
          {series.profit.map((height, index) => (
            <span
              key={index}
              className={cn(
                'flex-1 rounded-t-md',
                barColors[index % barColors.length],
              )}
              style={{ height: `${Math.max(12, height * 100)}%` }}
            />
          ))}
        </div>
        <div className="mt-auto grid grid-cols-2 gap-3">
          <div>
            <p className="text-sm text-subtle">Profit</p>
            <div className="mt-1">
              {value(<Money value={metrics?.expected_profit} />, 'text-2xl')}
            </div>
          </div>
          <div role="region" aria-label="Expected ROI">
            <p className="text-sm text-subtle">
              <GlossaryLabel label="Expected ROI" />
            </p>
            <div className="mt-1 text-coral-deep">
              {value(
                metrics?.expected_roi == null ? (
                  <span title="Undefined when nothing is bought">—</span>
                ) : (
                  <Count value={metrics.expected_roi} format={formatPct} />
                ),
                'text-2xl',
              )}
            </div>
          </div>
        </div>
      </Tile>

      <Tile
        label="Expected sell-through"
        title="Sell-Through"
        className="bg-peach"
        badge={
          plan &&
          !loading && (
            <span className="rounded-full bg-card px-2.5 py-1 text-xs font-semibold capitalize">
              {plan.solver.status}
            </span>
          )
        }
      >
        <svg
          viewBox="0 0 100 40"
          preserveAspectRatio="none"
          className="my-4 h-14 w-full"
          aria-hidden="true"
        >
          <defs>
            <linearGradient id="sell-through-fill" x1="0" x2="0" y1="0" y2="1">
              <stop
                offset="0"
                className="[stop-color:var(--coral-deep)]"
                stopOpacity="0.35"
              />
              <stop
                offset="1"
                className="[stop-color:var(--coral-deep)]"
                stopOpacity="0"
              />
            </linearGradient>
          </defs>
          <path
            d={`${path(series.sellThrough)} L100 40 L0 40 Z`}
            fill="url(#sell-through-fill)"
          />
          <path
            d={path(series.sellThrough)}
            className="fill-none stroke-coral-deep"
            strokeWidth="2"
            strokeLinecap="round"
          />
        </svg>
        <div className="mt-auto grid grid-cols-2 gap-3">
          <div>
            <p className="text-sm text-subtle">
              <GlossaryLabel label="Sell-through" />
            </p>
            <div className="mt-1">
              {value(
                metrics && (
                  <Count
                    value={metrics.expected_sell_through}
                    format={formatPct}
                  />
                ),
                'text-2xl',
              )}
            </div>
          </div>
          <div role="region" aria-label="Expected unsold cost">
            <p className="text-sm text-subtle">Unsold Cost</p>
            <div className="mt-1">
              {value(
                <Money value={metrics?.expected_unsold_cost} />,
                'text-2xl',
              )}
            </div>
          </div>
        </div>
      </Tile>

      <Tile
        label="Lines"
        title="Lines Bought"
        className="bg-navy text-navy-foreground"
        badge={<Archive className="size-5 text-amber" aria-hidden="true" />}
      >
        <div
          className="my-5 grid w-fit grid-cols-8 gap-x-5 gap-y-2.5"
          aria-hidden="true"
          title="Amber: hotel lines · peach: flight lines · grey: below 50% sell-through"
        >
          {series.dots.map((dot, index) => (
            <span
              key={index}
              className={cn(
                'size-2.5 rounded-full',
                dot === 'hotel' && 'bg-amber',
                dot === 'flight' && 'bg-peach',
                dot === 'risk' && 'bg-white/35',
              )}
            />
          ))}
        </div>
        <div className="mt-auto flex items-end justify-between gap-3">
          {value(
            metrics && <Count value={metrics.lines} format={formatNumber} />,
          )}
          {metrics && (
            <p className="text-sm text-navy-foreground/75">
              {formatNumber(metrics.units_bought)} units bought
            </p>
          )}
        </div>
      </Tile>
    </div>
  );
}
