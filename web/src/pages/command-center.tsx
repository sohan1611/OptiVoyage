import { useMemo } from 'react';
import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/empty-state';
import {
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
} from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { EChart } from '@/components/charts/EChart';
import type { ChartOption } from '@/components/charts/echarts';
import { chartColor } from '@/components/charts/theme';
import { useTheme } from '@/app/theme-context';
import { formatNumber } from '@/lib/format';
const weeks = [
  '23 Nov',
  '30 Nov',
  '07 Dec',
  '14 Dec',
  '21 Dec',
  '28 Dec',
  '04 Jan',
  '11 Jan',
  '18 Jan',
  '25 Jan',
  '01 Feb',
  '08 Feb',
];
const p10 = [820, 860, 910, 980, 1090, 1150, 1040, 990, 1060, 1120, 1180, 1250];
const p50 = [
  980, 1030, 1110, 1220, 1380, 1480, 1330, 1280, 1390, 1490, 1590, 1700,
];
const p90 = [
  1160, 1230, 1340, 1500, 1720, 1870, 1690, 1660, 1820, 1980, 2140, 2320,
];
export default function CommandCenter() {
  const { resolvedTheme } = useTheme();
  const option = useMemo<ChartOption>(() => {
    const blue = chartColor('--chart-2', resolvedTheme);
    return {
      grid: { left: 12, right: 20, top: 15, bottom: 12, containLabel: true },
      legend: { show: false },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (value) =>
          typeof value === 'number' ? formatNumber(value) : String(value),
      },
      xAxis: {
        type: 'category',
        data: weeks,
        boundaryGap: false,
        axisLabel: { hideOverlap: true, margin: 14 },
      },
      yAxis: {
        type: 'value',
        name: 'Room-nights',
        nameTextStyle: { align: 'left' },
        axisLabel: { formatter: (value: number) => formatNumber(value) },
        splitNumber: 4,
      },
      series: [
        {
          name: 'P10',
          type: 'line',
          data: p10,
          stack: 'uncertainty',
          symbol: 'none',
          lineStyle: { opacity: 0 },
          areaStyle: { opacity: 0 },
          emphasis: { disabled: true },
        },
        {
          name: 'P10–P90 range',
          type: 'line',
          data: p90.map((value, index) => value - (p10[index] ?? 0)),
          stack: 'uncertainty',
          symbol: 'none',
          lineStyle: { opacity: 0 },
          areaStyle: { color: blue, opacity: 0.13 },
          tooltip: { show: false },
          emphasis: { disabled: true },
        },
        {
          name: 'P50',
          type: 'line',
          data: p50,
          symbol: 'none',
          lineStyle: { color: blue, width: 3 },
          itemStyle: { color: blue },
        },
        {
          name: 'P90',
          type: 'line',
          data: p90,
          symbol: 'none',
          lineStyle: { opacity: 0 },
          emphasis: { disabled: true },
        },
      ],
    };
  }, [resolvedTheme]);
  return (
    <>
      <PageHeader
        eyebrow="Plan / Your decision desk"
        title="Command Center"
        description="Turn a fixed budget into a clear hotel and flight pre-buy strategy, with the upside and downside in view."
        actions={<Badge variant="outline">Foundation preview</Badge>}
      />
      <div className="grid items-start gap-6 2xl:grid-cols-[1fr_1.15fr]">
        <EmptyState
          description="Your portfolio at a glance, from capital committed to the next inventory opportunity."
          panels={[
            'Budget utilization and expected profit',
            'Recommended pre-buy mix',
            'Portfolio risk and downside exposure',
            'Priority inventory opportunities',
          ]}
        />
        <Card className="min-w-0">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <CardTitle>Demand, with a range.</CardTitle>
              <Badge variant="info">Preview</Badge>
            </div>
            <CardDescription>
              12 weeks of illustrative hotel demand. Static mock data.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="mb-5 flex flex-wrap gap-5 text-xs text-subtle">
              <span className="flex items-center gap-2">
                <span className="h-0.5 w-5 bg-chart-2" />
                P50 forecast
              </span>
              <span className="flex items-center gap-2">
                <span className="h-3 w-5 rounded-sm border border-blue/30 bg-blue/15" />
                P10–P90 range
              </span>
            </div>
            <EChart
              option={option}
              height={280}
              ariaLabel="Preview: twelve-week hotel demand fan chart, showing a P50 forecast from 980 to 1,700 room-nights inside a P10 to P90 uncertainty range."
            />
            <p className="mt-4 border-t pt-4 text-xs leading-relaxed text-subtle">
              Illustrative demand only. No inventory recommendation has been
              generated.
            </p>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
