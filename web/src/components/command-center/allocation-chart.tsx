import { useMemo } from 'react';
import { useTheme } from '@/app/theme-context';
import type { PlanResponse } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import type { ChartOption } from '@/components/charts/echarts';
import { chartColor } from '@/components/charts/theme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { formatINR, formatINRWithExact, formatNumber } from '@/lib/format';

export function AllocationChart({
  allocation,
}: {
  allocation: PlanResponse['allocation'];
}) {
  const { resolvedTheme } = useTheme();
  const option = useMemo<ChartOption>(() => {
    const slices = [...allocation.by_destination]
      .sort((a, b) => b.spend - a.spend)
      .slice(0, 10);
    return {
      grid: { left: 8, right: 20, top: 8, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'item',
        renderMode: 'richText',
        formatter: (params) => {
          const point = Array.isArray(params) ? params[0] : params;
          const slice = point ? slices[point.dataIndex] : undefined;
          return slice
            ? `${slice.label}\nSpend: ${formatINRWithExact(slice.spend)}\nUnits: ${formatNumber(slice.units)}\nExpected profit: ${formatINRWithExact(slice.expected_profit)}`
            : '';
        },
      },
      xAxis: {
        type: 'value',
        name: 'Spend (INR)',
        axisLabel: { formatter: (value: number) => formatINR(value) },
        splitNumber: 3,
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: slices.map((slice) => slice.label),
        axisLabel: { width: 85, overflow: 'truncate' },
      },
      series: [
        {
          type: 'bar',
          data: slices.map((slice) => slice.spend),
          barMaxWidth: 18,
          itemStyle: {
            color: chartColor('--chart-2', resolvedTheme),
            borderRadius: [0, 4, 4, 0],
          },
        },
      ],
    };
  }, [allocation, resolvedTheme]);
  return (
    <Card className="min-h-[470px] min-w-0">
      <CardHeader>
        <CardTitle>Allocation by destination</CardTitle>
        <p className="text-sm text-subtle">
          Top 10 destinations by inventory spend
        </p>
      </CardHeader>
      <CardContent>
        <EChart
          option={option}
          height={340}
          ariaLabel="Inventory spend by destination"
          summary={allocation.by_destination
            .slice()
            .sort((a, b) => b.spend - a.spend)
            .slice(0, 10)
            .map(
              (slice) =>
                slice.label +
                ': ' +
                formatINRWithExact(slice.spend) +
                ' spend, ' +
                formatNumber(slice.units) +
                ' units.',
            )
            .join(' ')}
        />
      </CardContent>
    </Card>
  );
}
