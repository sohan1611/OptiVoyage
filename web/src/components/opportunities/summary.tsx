import { GlossaryLabel } from '@/components/ui/glossary';
import type { OpportunityPage } from '@/api/types';
import { formatNumber, formatPct } from '@/lib/format';

export function OpportunitySummary({
  items,
}: {
  items: OpportunityPage['items'];
}) {
  const discounts = items
    .map((item) => item.rate_discount)
    .sort((a, b) => a - b);
  const middle = Math.floor(discounts.length / 2);
  const median = discounts.length
    ? discounts.length % 2
      ? discounts[middle]!
      : (discounts[middle - 1]! + discounts[middle]!) / 2
    : null;
  const fields = [
    ['Opportunities', formatNumber(items.length)],
    [
      'Total P50 demand',
      formatNumber(items.reduce((sum, item) => sum + item.demand_p50, 0)),
    ],
    ['Median discount', median === null ? '—' : formatPct(median)],
  ];
  return (
    <dl
      aria-label="Opportunity summary"
      aria-live="polite"
      className="grid gap-4 sm:grid-cols-3"
    >
      {fields.map(([label, value]) => (
        <div key={label} className="rounded-xl border bg-card p-5">
          <dt className="text-sm text-subtle">
            <GlossaryLabel label={label ?? ''} />
          </dt>
          <dd className="mt-2 text-2xl font-semibold tabular-nums">{value}</dd>
          {label === 'Total P50 demand' && (
            <p className="mt-1 text-xs text-subtle">
              Room-nights and seats combined
            </p>
          )}
        </div>
      ))}
    </dl>
  );
}
