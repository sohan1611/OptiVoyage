import type { PlanResponse } from '@/api/types';
import { Amount } from '@/components/ui/amount';
import { formatINRWithExact, formatNumber, formatPct } from '@/lib/format';
import { cn } from '@/lib/utils';

export function AllocationChart({
  allocation,
}: {
  allocation: PlanResponse['allocation'];
}) {
  const destinations = [...allocation.by_destination].sort(
    (a, b) => b.spend - a.spend,
  );
  const additional = destinations.slice(3);
  const total = destinations.reduce(
    (sum, destination) => sum + destination.spend,
    0,
  );
  const slices = destinations.slice(0, 3);
  if (additional.length) {
    slices.push({
      key: 'other-destinations',
      label: 'Other',
      spend: additional.reduce((sum, item) => sum + item.spend, 0),
      units: additional.reduce((sum, item) => sum + item.units, 0),
      expected_profit: additional.reduce(
        (sum, item) => sum + item.expected_profit,
        0,
      ),
    });
  }
  return (
    <section
      id="plan-allocation"
      aria-labelledby="allocation-title"
      className="min-w-0"
    >
      <h2 id="allocation-title" className="text-lg font-semibold">
        Allocation by destination
      </h2>
      <p className="mt-1 text-sm text-subtle">
        Share of planned inventory spend
      </p>
      {slices.length ? (
        <ul
          aria-label="Inventory spend by destination"
          className="mt-5 space-y-4"
        >
          {slices.map((slice, index) => (
            <li
              key={slice.key}
              title={`${slice.label}: ${formatINRWithExact(slice.spend)} spend, ${formatNumber(slice.units)} units, ${formatINRWithExact(slice.expected_profit)} expected profit`}
            >
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
                <span className="font-medium">{slice.label}</span>
                <span className="text-subtle">
                  <Amount value={slice.spend} /> ·{' '}
                  {total > 0 ? formatPct(slice.spend / total) : '—'}
                </span>
              </div>
              <div
                className="mt-2 h-2 overflow-hidden rounded-sm bg-linen"
                aria-hidden="true"
              >
                <div
                  className={cn(
                    'h-full rounded-sm',
                    index === 0 ? 'bg-champagne' : 'bg-chart-muted',
                  )}
                  style={{
                    width: total > 0 ? formatPct(slice.spend / total, 2) : '0%',
                  }}
                />
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-4 text-sm text-subtle">
          This plan has no spend to allocate. Review your budget or planning
          constraints.
        </p>
      )}
    </section>
  );
}
