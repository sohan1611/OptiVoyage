import type { PlanResponse } from '@/api/types';
import { Amount } from '@/components/ui/amount';
import { formatINRWithExact, formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';

const TOP = 5;
const fills = [
  'bg-amber',
  'bg-peach',
  'bg-peach',
  'bg-lavender',
  'bg-lavender',
];

/** Top destinations by spend as labelled bars on the navy feature card. */
export function AllocationChart({
  allocation,
}: {
  allocation: PlanResponse['allocation'];
}) {
  const slices = [...allocation.by_destination]
    .sort((a, b) => b.spend - a.spend)
    .slice(0, TOP);
  const max = slices[0]?.spend ?? 0;
  return (
    <section
      aria-labelledby="allocation-title"
      className="flex h-full min-h-[460px] min-w-0 flex-col rounded-[28px] bg-navy p-6 text-navy-foreground shadow-soft sm:p-7"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2
            id="allocation-title"
            className="text-xl font-semibold tracking-tight"
          >
            Allocation by Destination
          </h2>
          <p className="mt-1 text-sm text-navy-foreground/75">
            Top {slices.length} destinations by inventory spend
          </p>
        </div>
        <span className="rounded-full bg-navy-2 px-3 py-1 text-xs font-semibold">
          Top {slices.length}
        </span>
      </div>
      <ul
        aria-label="Inventory spend by destination"
        className="mt-auto space-y-5 pt-10"
      >
        {slices.map((slice, index) => (
          <li
            key={slice.label}
            title={`${slice.label}: ${formatINRWithExact(slice.spend)} spend, ${formatNumber(slice.units)} units, ${formatINRWithExact(slice.expected_profit)} expected profit`}
          >
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium">{slice.label}</span>
              <span className={cn('tabular-nums', index === 0 && 'text-amber')}>
                <Amount value={slice.spend} />
              </span>
            </div>
            <div
              className="mt-2 h-2.5 overflow-hidden rounded-full bg-navy-2"
              aria-hidden="true"
            >
              <div
                className={cn('h-full rounded-full', fills[index])}
                style={{
                  width: `${max ? Math.max(4, (slice.spend / max) * 88) : 0}%`,
                }}
              />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
