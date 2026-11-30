import { GlossaryLabel } from '@/components/ui/glossary';
import { MetricStrip } from '@/components/ui/metric-strip';
import type { OpportunityPage } from '@/api/types';
import { formatNumber, formatPct } from '@/lib/format';

export function OpportunitySummary({
  items,
  shortlisted,
}: {
  items: OpportunityPage['items'];
  shortlisted: number;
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
  const average = (sum: number) => (items.length ? sum / items.length : null);
  const averageScore = average(
    items.reduce((sum, item) => sum + item.score, 0),
  );
  const demand = items.reduce((sum, item) => sum + item.demand_p50, 0);
  return (
    <MetricStrip
      label="Opportunity summary"
      className="lg:grid-cols-4"
      live="polite"
      metrics={[
        {
          label: 'Opportunities',
          term: 'Page opportunities',
          value: formatNumber(items.length),
          detail: 'Current page',
        },
        {
          label: 'Average score',
          value: averageScore == null ? '—' : formatNumber(averageScore, 2),
          detail: (
            <dl>
              <dt>
                <GlossaryLabel label="Total P50 demand" />
              </dt>
              <dd>{formatNumber(demand)} room-nights and seats</dd>
            </dl>
          ),
        },
        {
          label: 'Average discount',
          value: formatPct(
            average(discounts.reduce((sum, discount) => sum + discount, 0)),
          ),
          detail: (
            <dl>
              <dt>Median discount</dt>
              <dd>{formatPct(median)}</dd>
            </dl>
          ),
        },
        {
          label: 'Shortlisted',
          value: formatNumber(shortlisted),
          detail: 'Selected offers',
        },
      ]}
    />
  );
}
