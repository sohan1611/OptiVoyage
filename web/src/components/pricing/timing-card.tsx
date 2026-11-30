import { Amount } from '@/components/ui/amount';
import { EmptyState } from '@/components/ui/empty-state';
import { format, parseISO } from 'date-fns';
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
  return (
    <Card className="min-w-0 overflow-hidden">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <CardTitle>Buy now vs wait</CardTitle>
          <Badge
            aria-label="Purchase recommendation"
            variant={
              timing.recommendation === 'buy_now' ? 'success' : 'warning'
            }
          >
            {timing.recommendation === 'buy_now' ? 'Buy now' : 'Wait'}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        <dl className="grid gap-4 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-xs text-subtle">Buy by</dt>
            <dd className="mt-1 font-medium">
              {format(parseISO(timing.buy_by), 'dd MMM yyyy')}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-subtle">Expected rate change</dt>
            <dd className="mt-1 font-mono">
              {<Amount value={timing.expected_rate_change} />}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-subtle">Availability at purchase</dt>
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
              ariaLabel="Expected unit cost and availability over coming weeks with recommended purchase week highlighted"
              summary={
                timing.rationale +
                ' Buy by ' +
                format(parseISO(timing.buy_by), 'dd MMM yyyy') +
                '; expected rate change ' +
                formatINRWithExact(timing.expected_rate_change) +
                '; availability ' +
                formatPct(timing.availability_probability) +
                '.'
              }
            />
            <p className="text-xs text-subtle">
              Recommended purchase:{' '}
              {recommendedTimingWeek(timing) === 0
                ? 'this week'
                : `in ${formatNumber(recommendedTimingWeek(timing))} weeks`}
              .
            </p>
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
