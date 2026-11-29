import { GlossaryLabel } from '@/components/ui/glossary';
import type { ModelMetrics } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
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
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Card className="min-h-56">
        <CardHeader>
          <CardTitle className="text-sm text-subtle">
            <GlossaryLabel label="Forecast WAPE" />
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-3xl font-semibold tabular-nums">
            {formatPct(metrics.wape)}
          </p>
          <p className="mt-3 text-sm text-subtle">
            {improvement === null
              ? 'Seasonal naive comparison unavailable'
              : (improvement > 0 ? '−' : improvement < 0 ? '+' : '') +
                formatPct(Math.abs(improvement), 0) +
                ' vs seasonal naive'}
          </p>
        </CardContent>
      </Card>
      <Card className="min-h-56">
        <CardHeader>
          <CardTitle className="text-sm text-subtle">
            <GlossaryLabel label="P10–P90 coverage" />
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-3xl font-semibold tabular-nums">
            {formatPct(metrics.coverage_p10_p90)}
          </p>
          <Badge className="mt-3" variant={calibrated ? 'success' : 'warning'}>
            {calibrated
              ? 'Within 75–85% tolerance'
              : 'Outside 75–85% tolerance'}
          </Badge>
          <p className="mt-2 text-xs text-subtle">Nominal target: 80%</p>
        </CardContent>
      </Card>
      <Card className="min-h-56">
        <CardHeader>
          <CardTitle className="text-sm text-subtle">Pinball loss</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-3xl font-semibold tabular-nums">
            {formatNumber(metrics.pinball, 3)}
          </p>
          <p className="mt-3 text-sm text-subtle">
            Quantile forecast error · lower is better
          </p>
        </CardContent>
      </Card>
      <Card className="min-h-56">
        <CardHeader>
          <CardTitle className="text-sm text-subtle">Forecast bias</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-3xl font-semibold tabular-nums">
            {metrics.bias >= 0 ? '+' : ''}
            {formatPct(metrics.bias)}
          </p>
          <p className="mt-3 text-sm text-subtle">
            Signed error · zero is ideal
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
