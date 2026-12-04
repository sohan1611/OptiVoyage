import { OrderDeadline } from '@/components/ui/order-deadline';
import { deadlineDate, deadlineLabels } from '@/lib/order-deadline';
import { Amount } from '@/components/ui/amount';
import { EmptyState } from '@/components/ui/empty-state';
import type { TimingAnalysis } from '@/api/types';
import { useTheme } from '@/app/theme-context';
import { EChart } from '@/components/charts/EChart';
import {
  buildTimingOption,
  recommendedTimingWeek,
} from '@/components/charts/analysis-options';
import { demandColors } from '@/components/charts/theme';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { formatINRWithExact, formatNumber, formatPct } from '@/lib/format';

export function TimingCard({ timing }: { timing: TimingAnalysis }) {
  const { resolvedTheme } = useTheme();
  const expired = timing.deadline_status === 'expired';
  const buyNow = timing.recommendation === 'buy_now';
  return (
    <Card appearance="section" className="overflow-hidden">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <CardTitle>
            {expired ? 'Purchase timing' : 'Buy now vs wait'}
          </CardTitle>
          <Badge
            aria-label="Purchase recommendation"
            variant={expired ? 'warning' : 'outline'}
          >
            {expired ? 'Offer expired' : buyNow ? 'Buy now' : 'Wait'}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="rounded-md border bg-parchment p-4">
          <p className="eyebrow mb-1">Decision note</p>
          <p className="font-editorial text-2xl leading-tight">
            {expired
              ? 'Review the expired quote'
              : buyNow
                ? 'Buy before the quote expires'
                : 'Wait for the recommended purchase window'}
          </p>
        </div>
        {expired && (
          <p className="text-sm text-warning">
            {buyNow
              ? 'The model favored an immediate purchase. This quote is no longer available.'
              : 'Purchase recommendation for this offer: Wait.'}
          </p>
        )}
        <dl className="grid gap-4 text-sm sm:grid-cols-3 lg:grid-cols-2">
          <div>
            <dt className="text-xs text-subtle">Order by</dt>
            <dd className="mt-1 font-medium">
              <OrderDeadline
                date={timing.order_deadline}
                status={timing.deadline_status}
              />
            </dd>
            {timing.offer_expiry_reason && (
              <dd className="text-subtle">{timing.offer_expiry_reason}</dd>
            )}
          </div>
          <div>
            <dt className="text-xs text-subtle">
              Expected cost of waiting per unit
            </dt>
            <dd className="mt-1 font-mono">
              <Amount value={timing.expected_cost_of_waiting} />
            </dd>
          </div>
          <div>
            <dt className="text-xs text-subtle">Quote age</dt>
            <dd className="mt-1 flex flex-wrap items-center gap-2">
              {timing.quote_age_weeks == null
                ? '—'
                : formatNumber(timing.quote_age_weeks) +
                  (timing.quote_age_weeks === 1 ? ' week' : ' weeks')}
              {timing.stale_quote && (
                <Badge variant="warning">Stale quote</Badge>
              )}
            </dd>
            {timing.quote_age_reason && (
              <dd className="text-subtle">{timing.quote_age_reason}</dd>
            )}
          </div>
          <div>
            <dt className="text-xs text-subtle">Expected rate change</dt>
            <dd className="mt-1 font-mono">
              {<Amount value={timing.expected_rate_change} />}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-subtle">
              {expired ? 'Modeled availability' : 'Availability at purchase'}
            </dt>
            <dd className="mt-1 font-mono">
              {formatPct(timing.availability_probability)}
            </dd>
          </div>
        </dl>
        <p className="text-sm leading-relaxed text-subtle">
          {timing.rationale}
        </p>
        {timing.points.length ? (
          <>
            <EChart
              option={buildTimingOption(timing, demandColors(resolvedTheme))}
              height={280}
              ariaLabel={
                expired
                  ? 'Expected unit cost and availability for the expired quote'
                  : 'Expected unit cost and availability over coming weeks with recommended purchase week highlighted'
              }
              summary={
                timing.rationale +
                ' Order by ' +
                deadlineDate(timing.order_deadline) +
                '. ' +
                deadlineLabels[timing.deadline_status] +
                '. Expected rate change ' +
                formatINRWithExact(timing.expected_rate_change) +
                '. Availability ' +
                formatPct(timing.availability_probability) +
                '.'
              }
            />
            {!expired && (
              <p className="text-xs text-subtle">
                Recommended purchase:{' '}
                {recommendedTimingWeek(timing) === 0
                  ? 'this week'
                  : `in ${formatNumber(recommendedTimingWeek(timing))} weeks`}
                .
              </p>
            )}
          </>
        ) : (
          <EmptyState
            title="No data available"
            description="No purchase timing projections available. Choose a different product or travel week."
          />
        )}
      </CardContent>
    </Card>
  );
}
