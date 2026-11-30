import { GlossaryLabel } from '@/components/ui/glossary';
import type { ModelMetrics } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { MetricStrip } from '@/components/ui/metric-strip';
import { formatNumber, formatPct } from '@/lib/format';

export function MetricTiles({ metrics }: { metrics: ModelMetrics }) {
  const improvement =
    metrics.baseline_wape_seasonal_naive > 0
      ? (metrics.baseline_wape_seasonal_naive - metrics.wape) /
        metrics.baseline_wape_seasonal_naive
      : null;
  const calibrated =
    metrics.coverage_p10_p90 >= 0.75 && metrics.coverage_p10_p90 <= 0.85;
  return (
    <MetricStrip
      label="Model accuracy"
      className="lg:grid-cols-4 [&>section>div:nth-child(2)]:text-3xl [&>section>div:nth-child(2)]:font-medium"
      metrics={[
        {
          label: 'Forecast WAPE',
          term: <GlossaryLabel label="Forecast WAPE" />,
          value: (
            <span className="tabular-nums">{formatPct(metrics.wape)}</span>
          ),
          detail: (
            <span className="text-sm">
              {improvement === null
                ? 'Seasonal naive comparison unavailable'
                : (improvement > 0 ? '−' : improvement < 0 ? '+' : '') +
                  formatPct(Math.abs(improvement), 0) +
                  ' vs seasonal naive'}
            </span>
          ),
        },
        {
          label: 'P10–P90 coverage',
          term: <GlossaryLabel label="P10–P90 coverage" />,
          value: (
            <span className="tabular-nums">
              {formatPct(metrics.coverage_p10_p90)}
            </span>
          ),
          detail: (
            <>
              <Badge variant={calibrated ? 'success' : 'warning'}>
                {calibrated
                  ? 'Within 75–85% tolerance'
                  : 'Outside 75–85% tolerance'}
              </Badge>
              <span className="mt-1.5 block">Nominal target: 80%</span>
            </>
          ),
        },
        {
          label: 'Pinball loss',
          value: (
            <span className="tabular-nums">
              {formatNumber(metrics.pinball, 3)}
            </span>
          ),
          detail: 'Quantile forecast error · lower is better',
        },
        {
          label: 'Forecast bias',
          value: (
            <span className="tabular-nums">
              {metrics.bias >= 0 ? '+' : ''}
              {formatPct(metrics.bias)}
            </span>
          ),
          detail: 'Signed error · zero is ideal',
        },
      ]}
    />
  );
}
