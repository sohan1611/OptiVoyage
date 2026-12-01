import { useId } from 'react';
import type { ModelMetrics } from '@/api/types';
import type { ModelColors } from '@/components/charts/model-options';
import { MetricStrip } from '@/components/ui/metric-strip';
import { formatNumber, formatPct } from '@/lib/format';
import { CalibrationChart } from './calibration-chart';
import { SegmentTable } from './segment-panel';

export function RemainingDemand({
  metrics,
  colors,
}: {
  metrics: ModelMetrics;
  colors: ModelColors;
}) {
  const titleId = useId();
  const demand = metrics.remaining_demand;
  return (
    <section
      aria-labelledby={titleId}
      className="min-w-0 space-y-4 border-t pt-4"
    >
      <h2 id={titleId} className="text-lg font-semibold tracking-tight">
        Demand still to come
      </h2>
      {demand ? (
        <>
          <p className="text-sm text-subtle">
            Predicted demand uses the planner’s remaining-demand quantiles from
            data visible at the decision week. Realized demand is completed net
            bookings minus on-books at that week, floored at zero.
          </p>
          <p className="text-xs break-words text-subtle">
            Method · {demand.method}
          </p>
          <MetricStrip
            label="Remaining-demand accuracy"
            className="tabular-nums lg:grid-cols-4"
            metrics={[
              { label: 'WAPE', value: formatPct(demand.wape) },
              { label: 'Bias', value: formatPct(demand.bias) },
              {
                label: 'P10–P90 coverage',
                value: formatPct(demand.coverage_p10_p90),
              },
              { label: 'Rows', value: formatNumber(demand.rows) },
            ]}
          />
          <div className="grid min-w-0 gap-6 lg:grid-cols-2">
            <div className="min-w-0 space-y-3">
              <h3 className="font-semibold">Remaining-demand calibration</h3>
              <CalibrationChart
                points={demand.calibration}
                colors={colors}
                label="Remaining-demand nominal versus empirical calibration"
              />
            </div>
            <div className="min-w-0 space-y-3 border-t pt-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
              <h3 className="font-semibold">
                Remaining demand by decision lead
              </h3>
              <SegmentTable
                title="Remaining demand by decision lead"
                segments={demand.by_lead}
                showBaseline={demand.by_lead.some(
                  (segment) => segment.baseline_wape_seasonal_naive != null,
                )}
              />
            </div>
          </div>
        </>
      ) : (
        <div role="status" className="space-y-1">
          <p className="text-sm font-medium">
            Remaining-demand evaluation unavailable
          </p>
          <p className="text-sm text-subtle">
            {metrics.remaining_demand_unavailable_reason ??
              'This report was generated without a point-in-time remaining-demand evaluation.'}
          </p>
        </div>
      )}
    </section>
  );
}
