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
export type FanChartOptions = { colors: DemandColors; asOf: string };
const timestamp = (date: string) => Date.parse(`${date}T00:00:00Z`);

/** Builds weekly demand series in inventory units; quantiles must be non-crossing. */
export function buildFanChartOption(
  item: ItemForecast,
  opts: FanChartOptions,
): ChartOption {
  const { colors } = opts;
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
      data: item.forecast.map((p) => [timestamp(p.stay_week), p[low]]),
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
      data: item.forecast.map((p) => [
        timestamp(p.stay_week),
        p[high] - p[low],
      ]),
      tooltip: { show: false },
    });
  }
  series.push(
    {
      name: 'Observed bookings',
      type: 'bar',
      itemStyle: { color: colors.muted, opacity: 0.4 },
      data: item.history.map((p) => [timestamp(p.stay_week), p.bookings]),
    },
    {
      name: 'Unconstrained demand',
      type: 'line',
      symbol: 'none',
      smooth: false,
      lineStyle: { color: colors.blue },
      itemStyle: { color: colors.blue },
      data: item.history.map((p) => [timestamp(p.stay_week), p.unconstrained]),
    },
    {
      name: 'Sold out',
      type: 'scatter',
      symbol: 'triangle',
      symbolSize: 9,
      itemStyle: { color: colors.red },
      data: item.history
        .filter((p) => p.sold_out)
        .map((p) => [timestamp(p.stay_week), p.bookings]),
    },
    {
      name: 'P50',
      type: 'line',
      smooth: false,
      symbolSize: 7,
      itemStyle: { color: colors.coral },
      lineStyle: { color: colors.coral },
      data: item.forecast.map((p) => [timestamp(p.stay_week), p.q50]),
      markLine: {
        symbol: 'none',
        label: { formatter: 'As of', position: 'insideEndTop' },
        lineStyle: { color: colors.muted, type: 'dashed' },
        data: [{ xAxis: timestamp(opts.asOf) }],
      },
      // Event names live in the tooltip; printing them on the bands crowded the plot.
      markArea: {
        silent: true,
        itemStyle: { color: colors.coral, opacity: 0.07 },
        label: { show: false },
        data: item.events.map((event) => [
          {
            name: event.name + ' · ' + event.source,
            xAxis: timestamp(event.start_date),
          },
          { xAxis: timestamp(event.end_date) + 86400000 },
        ]),
      },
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
      data: item.forecast.map((point) => [
        timestamp(point.stay_week),
        point[quantile],
      ]),
    });
  }
  return {
    grid: { left: 8, right: 16, top: 56, bottom: 76, containLabel: true },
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
      top: 0,
    },
    xAxis: { type: 'time' },
    yAxis: {
      type: 'value',
      name: 'Demand (units)',
      axisLabel: { formatter: (value: number) => formatNumber(value) },
    },
    dataZoom: [
      {
        type: 'slider',
        startValue: timestamp(
          item.history.at(-26)?.stay_week ?? item.forecast[0]!.stay_week,
        ),
        endValue: timestamp(item.forecast.at(-1)!.stay_week),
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
        const forecast = item.forecast.find((p) => p.stay_week === week);
        const history = item.history.find((p) => p.stay_week === week);
        const start = timestamp(week);
        const events = item.events
          .filter(
            (event) =>
              timestamp(event.start_date) < start + 7 * 86400000 &&
              timestamp(event.end_date) >= start,
          )
          .map((event) => `\n${event.name} · ${event.source}`)
          .join('');
        return forecast
          ? `${week}\nP10 / P50 / P90: ${formatNumber(forecast.q10)} / ${formatNumber(forecast.q50)} / ${formatNumber(forecast.q90)}\nP05 / P95: ${formatNumber(forecast.q05)} / ${formatNumber(forecast.q95)}${events}\nClick P50 to inspect drivers`
          : history
            ? `${week}\nBookings: ${formatNumber(history.bookings)}\nUnconstrained: ${formatNumber(history.unconstrained)}${history.sold_out ? '\nSold out' : ''}${events}`
            : week + events;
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
  const values = heatmap.cells.map((cell) => cell.p50);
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
        const cell = point ? heatmap.cells[point.dataIndex] : undefined;
        const name = heatmap.destinations.find(
          (d) => d.destination_id === cell?.destination_id,
        )?.name;
        return cell
          ? `${name} · ${cell.week}\nP10: ${formatNumber(cell.p10)}\nP50: ${formatNumber(cell.p50)}\nP90: ${formatNumber(cell.p90)}\nYoY: ${cell.yoy_lift === null ? 'Unavailable' : formatPct(cell.yoy_lift)}${cell.event ? `\n${cell.event}` : ''}`
          : '';
      },
    },
    series: [
      {
        type: 'heatmap',
        data: heatmap.cells.map((cell) => [
          heatmap.weeks.indexOf(cell.week),
          heatmap.destinations.findIndex(
            (d) => d.destination_id === cell.destination_id,
          ),
          cell.p50,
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
export function hiddenDemand(item: ItemForecast): number {
  return item.history
    .slice(-52)
    .reduce((sum, p) => sum + p.unconstrained - p.bookings, 0);
}
