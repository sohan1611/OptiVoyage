import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useEffect, useMemo, useRef, useState } from 'react';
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

function contributionText(value: number, unit: string) {
  const signed =
    (value > 0 ? '+' : '') +
    formatNumber(value, Number.isInteger(value) ? 0 : 2);
  const effect =
    value < 0 ? 'lowers demand' : value > 0 ? 'raises demand' : 'no change';
  return signed + ' ' + unit + ' (' + effect + ')';
}

function DriversTable({ item, unit }: { item: ItemForecast; unit: string }) {
  return (
    <Table aria-label="Demand drivers">
      <TableHeader>
        <TableRow>
          <TableHead scope="col">Driver</TableHead>
          <TableHead scope="col">Contribution</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {item.drivers.map((driver) => (
          <TableRow key={driver.feature}>
            <TableHead scope="row">{driver.label}</TableHead>
            <TableCell>{contributionText(driver.contribution, unit)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function DriversPanel({ item }: { item: ItemForecast }) {
  const unit = item.product.kind === 'hotel_room' ? 'room-nights' : 'seats';
  const { resolvedTheme } = useTheme();
  const content = useRef<HTMLDivElement>(null);
  const [showChart, setShowChart] = useState(false);
  useEffect(() => {
    const panel = content.current!;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setShowChart(entry.contentRect.width >= 432);
    });
    observer.observe(panel);
    return () => observer.disconnect();
  }, []);
  const option = useMemo<ChartOption>(() => {
    const colors = demandColors(resolvedTheme);
    return {
      grid: { left: 8, right: 30, top: 8, bottom: 40, containLabel: true },
      xAxis: {
        type: 'value',
        name: unit,
        nameGap: 28,
        nameLocation: 'middle',
        axisLabel: { formatter: (value: number) => formatNumber(value) },
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: item.drivers.map((d) => d.label),
        axisLabel: { width: 125, overflow: 'break' },
      },
      tooltip: {
        trigger: 'item',
        renderMode: 'richText',
        formatter: (params) => {
          const index = Array.isArray(params)
            ? params[0]?.dataIndex
            : params.dataIndex;
          const driver = index === undefined ? undefined : item.drivers[index];
          return driver
            ? driver.label + '\n' + contributionText(driver.contribution, unit)
            : '';
        },
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 20,
          data: item.drivers.map((d) => ({
            value: d.contribution,
            itemStyle: {
              color: d.contribution >= 0 ? colors.coral : colors.blue,
              decal:
                d.contribution < 0
                  ? {
                      color: colors.surface,
                      dashArrayX: [1, 0],
                      dashArrayY: [2, 4],
                      rotation: -Math.PI / 4,
                    }
                  : undefined,
            },
          })),
        },
      ],
    };
  }, [item, resolvedTheme, unit]);
  return (
    <Card appearance="section" id="demand-drivers">
      <CardHeader>
        <CardTitle>What drives this week?</CardTitle>
        <p className="text-sm text-subtle">
          {format(parseISO(item.driver_week), 'dd MMM yyyy')} · contributions in{' '}
          {unit}
        </p>
      </CardHeader>
      <CardContent>
        <div ref={content} className="mb-3">
          {item.driver_availability.available && item.drivers.length > 0 ? (
            showChart ? (
              <EChart
                option={option}
                height={Math.max(240, item.drivers.length * 36 + 48)}
                ariaLabel="Demand drivers for selected week"
                summary={item.drivers
                  .map(
                    (driver) =>
                      driver.label +
                      ' · ' +
                      contributionText(driver.contribution, unit),
                  )
                  .join('. ')}
                tableContent={<DriversTable item={item} unit={unit} />}
              />
            ) : (
              <DriversTable item={item} unit={unit} />
            )
          ) : (
            <EmptyState
              title="Demand drivers unavailable"
              description={
                item.driver_availability.reason ??
                'Choose another forecast week to inspect its demand drivers.'
              }
            />
          )}
        </div>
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
