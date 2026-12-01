import type { ModelMetrics } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import {
  buildCalibrationOption,
  type ModelColors,
} from '@/components/charts/model-options';
import { EmptyState } from '@/components/ui/empty-state';
import { formatPct } from '@/lib/format';

export function CalibrationChart({
  points,
  colors,
  label,
}: {
  points: ModelMetrics['calibration'];
  colors: ModelColors;
  label: string;
}) {
  if (!points.length)
    return (
      <EmptyState
        title="No data available"
        description="No calibration observations available. Review the overall metrics or inspect a product forecast in Demand Explorer."
      />
    );

  const observations = points
    .map(
      ({ nominal, empirical }) =>
        `Nominal ${formatPct(nominal)}, empirical ${formatPct(empirical)}.`,
    )
    .join(' ');
  return (
    <EChart
      option={buildCalibrationOption(points, colors)}
      ariaLabel={label}
      summary={`Perfect calibration follows the diagonal. ${observations}`}
    />
  );
}
