import { useMemo } from 'react';
import { format, parseISO } from 'date-fns';
import type { ItemForecast } from '@/api/types';
import { useTheme } from '@/app/theme-context';
import { EChart } from '@/components/charts/EChart';
import type { ChartOption } from '@/components/charts/echarts';
import { demandColors } from '@/components/charts/theme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { Badge } from '@/components/ui/badge';
import { formatNumber } from '@/lib/format';

export function DriversPanel({ item }: { item: ItemForecast }) {
  const { resolvedTheme } = useTheme();
  const option = useMemo<ChartOption>(() => {
    const colors = demandColors(resolvedTheme);
    return {
      grid: { left: 8, right: 50, top: 8, bottom: 24, containLabel: true },
      xAxis: {
        type: 'value',
        name: 'Demand contribution (units)',
        axisLabel: { formatter: (value: number) => formatNumber(value) },
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: item.drivers.map((d) => d.label),
        axisLabel: { width: 110, overflow: 'truncate' },
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 20,
          label: {
            show: true,
            position: 'right',
            formatter: (params) => formatNumber(Number(params.value)),
          },
          data: item.drivers.map((d) => ({
            value: d.contribution,
            itemStyle: {
              color: d.contribution >= 0 ? colors.coral : colors.blue,
            },
          })),
        },
      ],
    };
  }, [item, resolvedTheme]);
  return (
    <Card appearance="section">
      <CardHeader>
        <CardTitle>What drives this week?</CardTitle>
        <p className="text-sm text-subtle">
          {format(parseISO(item.driver_week), 'dd MMM yyyy')} · contributions in
          demand units
        </p>
      </CardHeader>
      <CardContent>
        {item.driver_availability.available && item.drivers.length > 0 ? (
          <>
            <EChart
              option={option}
              height={240}
              ariaLabel="Demand drivers for selected week"
              summary={item.drivers
                .map(
                  (driver) =>
                    driver.label +
                    ': ' +
                    formatNumber(driver.contribution) +
                    ' demand units.',
                )
                .join(' ')}
            />
            <ul className="sr-only">
              {item.drivers.map((d) => (
                <li key={d.feature}>
                  {d.label}: {formatNumber(d.contribution)} demand units
                </li>
              ))}
            </ul>
          </>
        ) : (
          <EmptyState
            title="Demand drivers unavailable"
            description={
              item.driver_availability.reason ??
              'Choose another forecast week to inspect its demand drivers.'
            }
          />
        )}
        <Badge variant="outline" className="max-w-full flex-wrap break-all">
          {item.model.name} · v{item.model.version}
        </Badge>
        <p className="mt-2 text-xs text-subtle">
          Trained {format(parseISO(item.model.trained_at), 'dd MMM yyyy')}
        </p>
      </CardContent>
    </Card>
  );
}
