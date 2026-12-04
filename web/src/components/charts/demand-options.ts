import {
  displayQuantiles,
  eventAnnotations,
  timestamp,
} from './demand-display';
import type { DemandHeatmap, ItemForecast } from '@/api/types';
import type { ChartOption } from './echarts';
import { formatNumber, formatPct } from '@/lib/format';

export type DemandColors = {
  coral: string;
  blue: string;
  red: string;
  muted: string;
  sequential: string[];
  diverging: string[];
  land: string;
  border: string;
  surface: string;
};
export type FanChartOptions = {
  colors: DemandColors;
  asOf: string;
  showEvents?: boolean;
};

/** Builds weekly demand series in inventory units; clamping quantiles for display. */
export function buildFanChartOption(
  item: ItemForecast,
  opts: FanChartOptions,
): ChartOption {
  const { colors, showEvents = true } = opts;
  const events = showEvents
    ? eventAnnotations(item.events, colors.muted)
    : undefined;
  const points = item.forecast.map((point) => {
    const q = displayQuantiles(point.q10, point.q50, point.q90);
    const inner = displayQuantiles(point.q25, q.q50, point.q75);
    const q25 = Math.max(q.q10, inner.q10);
    const q75 = Math.min(q.q90, inner.q90);
    return {
      ...point,
      ...q,
      q25,
      q75,
      q05: Math.max(0, Math.min(point.q05, q.q10)),
      q95: Math.max(point.q95, q.q90),
    };
  });
  const series: NonNullable<ChartOption['series']> = [];
  for (const [low, high, label, opacity] of [
    ['q05', 'q95', 'P05–P95', 0.13],
    ['q25', 'q75', 'P25–P75', 0.3],
  ] as const) {
    series.push({
      name: `${label} base`,
      type: 'line',
      stack: label,
      symbol: 'none',
      silent: true,
      lineStyle: { opacity: 0 },
      areaStyle: { opacity: 0 },
      data: points.map((p) => [timestamp(p.stay_week), p[low]]),
      tooltip: { show: false },
    });
    series.push({
      name: label,
      type: 'line',
      stack: label,
      symbol: 'none',
      silent: false,
      lineStyle: { opacity: 0 },
      areaStyle: { color: colors.coral, opacity },
      data: points.map((p) => [timestamp(p.stay_week), p[high] - p[low]]),
      tooltip: { show: false },
    });
  }
  series.push(
    {
      name: 'Observed bookings',
      type: 'bar',
      itemStyle: { color: colors.muted },
      data: item.history.map((p) => [
        timestamp(p.stay_week),
        Math.max(0, p.bookings),
      ]),
    },
    {
      name: 'Unconstrained demand',
      type: 'line',
      symbol: 'none',
      smooth: false,
      lineStyle: { color: colors.blue, type: 'solid' },
      itemStyle: { color: colors.blue },
      data: item.history.map((p) => [
        timestamp(p.stay_week),
        Math.max(0, p.unconstrained),
      ]),
    },
    {
      name: 'Sold out',
      type: 'scatter',
      symbol: 'triangle',
      symbolSize: 9,
      itemStyle: { color: colors.red },
      data: item.history
        .filter((p) => p.sold_out)
        .map((p) => [timestamp(p.stay_week), Math.max(0, p.bookings)]),
    },
    {
      name: 'P50',
      type: 'line',
      smooth: false,
      symbol: 'circle',
      symbolSize: 7,
      itemStyle: { color: colors.coral },
      lineStyle: { color: colors.coral },
      data: points.map((p) => [timestamp(p.stay_week), p.q50]),
      markLine: {
        symbol: 'none',
        label: { formatter: 'As of', position: 'insideEndTop' },
        lineStyle: { color: colors.muted, type: 'dashed' },
        data: [{ xAxis: timestamp(opts.asOf) }],
      },
      markArea: events?.markers,
    },
  );
  for (const [name, quantile, type] of [
    ['P10', 'q10', 'dashed'],
    ['P90', 'q90', 'dotted'],
  ] as const) {
    series.push({
      name,
      type: 'line',
      symbol: 'none',
      smooth: false,
      lineStyle: { color: colors.blue, type, width: 1.5 },
      itemStyle: { color: colors.blue },
      data: points.map((point) => [
        timestamp(point.stay_week),
        point[quantile],
      ]),
    });
  }
  return {
    grid: { left: 8, right: 16, top: 64, bottom: 76, containLabel: true },
    legend: {
      data: [
        'Observed bookings',
        'Unconstrained demand',
        'Sold out',
        'P10',
        'P50',
        'P90',
        'P05–P95',
        'P25–P75',
      ],
      type: 'scroll',
      top: 4,
    },
    xAxis: { type: 'time' },
    yAxis: {
      type: 'value',
      name: 'Demand (units)',
      min: 0,
      axisLabel: { formatter: (value: number) => formatNumber(value) },
    },
    dataZoom: [
      {
        type: 'slider',
        startValue: timestamp(
          item.history.at(-26)?.stay_week ??
            item.history[0]?.stay_week ??
            points[0]!.stay_week,
        ),
        endValue: timestamp(points.at(-1)!.stay_week),
        bottom: 8,
      },
      { type: 'inside' },
    ],
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      formatter: (params) => {
        const first = Array.isArray(params) ? params[0] : params;
        const value = first?.value;
        if (!Array.isArray(value)) return '';
        const week = new Date(Number(value[0])).toISOString().slice(0, 10);
        const forecast = points.find((p) => p.stay_week === week);
        const history = item.history.find((p) => p.stay_week === week);
        const eventNote =
          events
            ?.detailsAt(week)
            .map((detail) => '\n' + detail)
            .join('') ?? '';
        return forecast
          ? `${week}\nP10 / P50 / P90: ${formatNumber(forecast.q10)} / ${formatNumber(forecast.q50)} / ${formatNumber(forecast.q90)}\nP05 / P95: ${formatNumber(forecast.q05)} / ${formatNumber(forecast.q95)}${eventNote}\nClick P50 to inspect drivers`
          : history
            ? `${week}\nBookings: ${formatNumber(Math.max(0, history.bookings))}\nUnconstrained: ${formatNumber(Math.max(0, history.unconstrained))}${history.sold_out ? '\nSold out' : ''}${eventNote}`
            : week + eventNote;
      },
    },
    series,
  };
}

/** Builds a complete destination by week grid, coloured by median inventory demand. */
export function buildHeatmapOption(
  heatmap: DemandHeatmap,
  opts: { colors: DemandColors },
): ChartOption {
  const cells = heatmap.cells.map((cell) => ({
    ...cell,
    ...displayQuantiles(cell.p10, cell.p50, cell.p90),
  }));
  const values = cells.map((cell) => cell.q50);
  const short = new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  });
  return {
    grid: { left: 8, right: 12, top: 8, bottom: 64, containLabel: true },
    xAxis: {
      type: 'category',
      data: heatmap.weeks,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        hideOverlap: true,
        formatter: (value: string) => short.format(timestamp(value)),
      },
    },
    yAxis: {
      type: 'category',
      data: heatmap.destinations.map((d) => d.name),
      inverse: true,
      axisLine: { show: false },
      axisTick: { show: false },
    },
    visualMap: {
      min: Math.min(...values),
      max: Math.max(...values),
      calculable: false,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      itemWidth: 10,
      itemHeight: 160,
      text: ['Higher P50 demand', 'Lower'],
      textGap: 10,
      inRange: { color: opts.colors.sequential },
      formatter: (value) => formatNumber(Number(value)),
    },
    tooltip: {
      position: 'top',
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const cell = point ? cells[point.dataIndex] : undefined;
        const name = heatmap.destinations.find(
          (d) => d.destination_id === cell?.destination_id,
        )?.name;
        return cell
          ? `${name} · ${cell.week}\nP10: ${formatNumber(cell.q10)}\nP50: ${formatNumber(cell.q50)}\nP90: ${formatNumber(cell.q90)}\nYoY: ${cell.yoy_lift === null ? 'Unavailable' : formatPct(cell.yoy_lift)}${cell.event ? `\n${cell.event}` : ''}`
          : '';
      },
    },
    series: [
      {
        type: 'heatmap',
        data: cells.map((cell) => [
          heatmap.weeks.indexOf(cell.week),
          heatmap.destinations.findIndex(
            (d) => d.destination_id === cell.destination_id,
          ),
          cell.q50,
        ]),
        // A gap in the page colour separates cells so the grid reads as weeks, not a smear.
        itemStyle: {
          borderWidth: 2,
          borderColor: opts.colors.surface,
          borderRadius: 3,
        },
        emphasis: {
          itemStyle: { borderWidth: 2, borderColor: opts.colors.coral },
        },
      },
    ],
  };
}

/** Extracts a clicked weekly time coordinate without depending on a chart instance. */
export function clickedWeek(params: unknown): string | undefined {
  if (!params || typeof params !== 'object' || !('value' in params)) return;
  const value = params.value;
  if (!Array.isArray(value)) return;
  const time: unknown = value[0];
  if (typeof time !== 'number' && typeof time !== 'string') return;
  const date = new Date(time);
  return Number.isFinite(date.getTime())
    ? date.toISOString().slice(0, 10)
    : undefined;
}
export function clickedIndex(params: unknown): number | undefined {
  return params &&
    typeof params === 'object' &&
    'dataIndex' in params &&
    typeof params.dataIndex === 'number'
    ? params.dataIndex
    : undefined;
}
