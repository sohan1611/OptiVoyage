import { SkeletonGrid } from '@/components/ui/skeleton-grid';
import { EmptyState } from '@/components/ui/empty-state';
import { useMemo } from 'react';
import { format, parseISO } from 'date-fns';
import { useModelMetrics } from '@/api/hooks';
import { useTheme } from '@/app/theme-context';
import { EChart } from '@/components/charts/EChart';
import {
  buildBaselinesOption,
  buildCalibrationOption,
} from '@/components/charts/model-options';
import { demandColors } from '@/components/charts/theme';
import { QueryState } from '@/components/demand/query-state';
import { PageHeader } from '@/components/layout/page-header';
import { MetricTiles } from '@/components/model-lab/metric-tiles';
import { SegmentPanel } from '@/components/model-lab/segment-panel';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { formatPct } from '@/lib/format';

export default function ModelLab() {
  const query = useModelMetrics();
  const { resolvedTheme } = useTheme();
  const colors = useMemo(() => demandColors(resolvedTheme), [resolvedTheme]);
  const metrics = query.data;
  return (
    <div className="min-w-0 space-y-6">
      <PageHeader
        eyebrow="Understand / Know the signal"
        title="Model Lab"
        description="Inspect forecast accuracy, uncertainty and the demand hidden by sell-outs."
      />
      {query.error || !metrics ? (
        <QueryState
          error={query.error}
          retry={() => void query.refetch()}
          label="model metrics"
        >
          <div className="space-y-6">
            <SkeletonGrid
              count={4}
              className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
              heightClass="h-56"
            />
            <SkeletonGrid
              count={2}
              className="grid gap-6 xl:grid-cols-2"
              heightClass="h-[480px]"
            />
            <SkeletonGrid
              count={2}
              className="grid gap-6 xl:grid-cols-2"
              heightClass="h-[480px]"
            />
            <SkeletonGrid
              count={2}
              className="grid gap-6 xl:grid-cols-2"
              heightClass="h-[460px]"
            />
          </div>
        </QueryState>
      ) : (
        <>
          <MetricTiles metrics={metrics} />
          <div className="grid min-w-0 items-start gap-6 lg:grid-cols-2">
            <Card appearance="section">
              <CardHeader>
                <CardTitle>Against the baselines</CardTitle>
                <p className="text-sm text-subtle">
                  Weighted absolute percentage error (WAPE). Lower is better.
                </p>
              </CardHeader>
              <CardContent>
                <EChart
                  option={buildBaselinesOption(metrics, colors)}
                  ariaLabel="WAPE comparison with seasonal naive and moving average baselines"
                  summary={
                    'Model WAPE ' +
                    formatPct(metrics.wape) +
                    ', seasonal naive ' +
                    formatPct(metrics.baseline_wape_seasonal_naive) +
                    ', moving average ' +
                    formatPct(metrics.baseline_wape_moving_average) +
                    '.'
                  }
                />
                <p className="sr-only">
                  Model WAPE {formatPct(metrics.wape)}, seasonal naive{' '}
                  {formatPct(metrics.baseline_wape_seasonal_naive)}, moving
                  average {formatPct(metrics.baseline_wape_moving_average)}.
                </p>
              </CardContent>
            </Card>
            <Card appearance="section">
              <CardHeader>
                <CardTitle>Are the quantiles calibrated?</CardTitle>
                <p className="text-sm text-subtle">
                  Empirical vs nominal coverage. Shading marks ±5 percentage
                  points.
                </p>
              </CardHeader>
              <CardContent>
                {metrics.calibration.length ? (
                  <>
                    <EChart
                      option={buildCalibrationOption(
                        metrics.calibration,
                        colors,
                      )}
                      ariaLabel="Empirical versus nominal quantiles with diagonal reference and five point tolerance band"
                      summary={metrics.calibration
                        .map(
                          (point) =>
                            'Nominal ' +
                            formatPct(point.nominal) +
                            ': empirical ' +
                            formatPct(point.empirical) +
                            '.',
                        )
                        .join(' ')}
                    />
                    <p className="sr-only">
                      Perfect calibration follows the diagonal.{' '}
                      {metrics.calibration
                        .map(
                          (point) =>
                            'Nominal ' +
                            formatPct(point.nominal) +
                            ': empirical ' +
                            formatPct(point.empirical) +
                            '.',
                        )
                        .join(' ')}
                    </p>
                  </>
                ) : (
                  <EmptyState
                    title="No data available"
                    description="No calibration observations available. Review the overall metrics or inspect a product forecast in Demand Explorer."
                  />
                )}
              </CardContent>
            </Card>
          </div>
          <div className="grid min-w-0 items-start gap-6 lg:grid-cols-2">
            <div className="min-w-0 space-y-6">
              <SegmentPanel
                title="By decision lead"
                segments={metrics.by_lead}
                colors={colors}
              />
              <SegmentPanel
                title="By destination type"
                segments={metrics.by_dest_type}
                colors={colors}
              />
            </div>
            <div className="min-w-0 space-y-6 lg:border-l lg:pl-6">
              <Card appearance="section">
                <CardHeader>
                  <CardTitle>Recovering hidden demand</CardTitle>
                  <Badge variant="info">Unconstraining</Badge>
                </CardHeader>
                <CardContent className="space-y-4">
                  <p className="text-3xl font-semibold tabular-nums">
                    {formatPct(metrics.unconstraining_recovery, 0)}{' '}
                    <span className="text-base font-normal text-subtle">
                      of censored demand recovered
                    </span>
                  </p>
                  <dl className="grid grid-cols-2 gap-4 text-sm">
                    <div>
                      <dt className="text-subtle">Reconstruction WAPE</dt>
                      <dd className="mt-1 text-xl tabular-nums">
                        {formatPct(metrics.unconstraining_wape)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-subtle">Raw bookings WAPE</dt>
                      <dd className="mt-1 text-xl tabular-nums">
                        {formatPct(metrics.raw_bookings_wape)}
                      </dd>
                    </div>
                  </dl>
                  <p className="text-sm text-subtle">
                    Sell-outs hide customers who still wanted to book;
                    reconstructing that demand helps avoid under-buying
                    inventory in the next peak.
                  </p>
                </CardContent>
              </Card>
              <Card appearance="section">
                <CardHeader>
                  <CardTitle>Model card</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4 text-sm">
                  <dl className="space-y-2">
                    <div>
                      <dt className="text-subtle">Name</dt>
                      <dd className="font-medium break-words">
                        {metrics.model.name}
                      </dd>
                    </div>
                    <div>
                      <dt className="inline text-subtle">Version </dt>
                      <dd className="inline">{metrics.model.version}</dd>
                    </div>
                    <div>
                      <dt className="inline text-subtle">Trained </dt>
                      <dd className="inline">
                        {format(
                          parseISO(metrics.model.trained_at),
                          'dd MMM yyyy',
                        )}
                      </dd>
                    </div>
                  </dl>
                  <div>
                    <h3 className="font-medium">How it works</h3>
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-subtle">
                      <li>
                        Unconstrained demand target recovers lost bookings.
                      </li>
                      <li>
                        Destination seasonality captures local travel patterns.
                      </li>
                      <li>
                        LightGBM quantile models estimate demand and
                        uncertainty.
                      </li>
                      <li>
                        Conformal calibration adjusts the prediction intervals.
                      </li>
                    </ul>
                  </div>
                  <p
                    role="note"
                    className="rounded-lg border bg-secondary p-3 text-subtle"
                  >
                    Simulated data: these evaluation results describe a
                    synthetic travel market, not measured TBO.com production
                    performance.
                  </p>
                </CardContent>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
