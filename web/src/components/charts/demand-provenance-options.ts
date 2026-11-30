import type { ItemForecast } from '@/api/types';
import { formatNumber } from '@/lib/format';
import type { ChartOption } from './echarts';
import type { DemandColors } from './demand-options';

const timestamp = (date: string) => Date.parse(date + 'T00:00:00Z');
const days = 86_400_000;
const correction = 'Adjusted for demand lost when inventory sold out.';

function reconstructionNote(point: ItemForecast['series'][number]) {
  if (point.censoring_corrected)
    return (
      'Censoring corrected. ' + (point.reconstruction_reason ?? correction)
    );
  return point.reconstruction_reason ?? '';
}

/** Plots realized history, current bookings and the additional-demand forecast in native inventory units. */
export function buildDemandProvenanceOption(
  item: ItemForecast,
  colors: DemandColors,
): ChartOption {
  const cutoff = timestamp(item.as_of);
  const monday = cutoff - ((new Date(cutoff).getUTCDay() + 6) % 7) * days;
  const rows = item.series;
  const horizon = rows.filter((row) => timestamp(row.stay_week) >= monday);
  const observed = 'Observed net bookings';
  const reconstructed = 'Reconstructed demand';
  const onBooks = 'On-books inventory';
  const range = 'Remaining demand P10–P90';
  const median = 'Remaining demand P50';
  const corrected = 'Censoring corrected';
  const byDate = new Map(rows.map((row) => [timestamp(row.stay_week), row]));
  return {
    grid: { left: 8, right: 18, top: 65, bottom: 68, containLabel: true },
    legend: {
      data: [observed, reconstructed, onBooks, range, median, corrected],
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
        bottom: 6,
        startValue: rows.length
          ? timestamp(
              rows[Math.max(0, rows.length - horizon.length - 26)]!.stay_week,
            )
          : undefined,
      },
      { type: 'inside' },
    ],
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      formatter: (params) => {
        const first = Array.isArray(params) ? params[0] : params;
        const row = Array.isArray(first?.value)
          ? byDate.get(Number(first.value[0]))
          : undefined;
        if (!row) return '';
        const demand = row.remaining_demand;
        return [
          row.stay_week,
          observed + ': ' + formatNumber(row.observed_net_bookings),
          reconstructed +
            ': ' +
            (row.reconstructed_demand == null
              ? '—'
              : formatNumber(row.reconstructed_demand)),
          reconstructionNote(row),
          onBooks + ': ' + formatNumber(row.on_books),
          timestamp(row.stay_week) >= monday
            ? range +
              ': ' +
              formatNumber(demand.q10) +
              '–' +
              formatNumber(demand.q90) +
              ' · P50 ' +
              formatNumber(demand.q50)
            : '',
          ...item.events
            .filter(
              (event) =>
                timestamp(event.start_date) <
                  timestamp(row.stay_week) + 7 * days &&
                event.end_date >= row.stay_week,
            )
            .map((event) => event.name + ' · ' + event.source),
        ]
          .filter(Boolean)
          .join('\n');
      },
    },
    series: [
      {
        type: 'bar',
        name: observed,
        itemStyle: { color: colors.muted, opacity: 0.55 },
        data: rows.map((row) => [
          timestamp(row.stay_week),
          row.observed_net_bookings,
        ]),
      },
      {
        type: 'line',
        name: reconstructed,
        symbol: 'none',
        itemStyle: { color: colors.blue },
        data: rows.map((row) => ({
          value: [timestamp(row.stay_week), row.reconstructed_demand],
          tableNote: reconstructionNote(row),
        })),
      },
      {
        type: 'line',
        name: onBooks,
        symbol: 'none',
        lineStyle: { type: 'dashed' },
        itemStyle: { color: colors.red },
        data: horizon.map((row) => [timestamp(row.stay_week), row.on_books]),
      },
      {
        type: 'line',
        name: range + ' base',
        stack: 'remaining',
        symbol: 'none',
        silent: true,
        lineStyle: { opacity: 0 },
        areaStyle: { opacity: 0 },
        tooltip: { show: false },
        data: horizon.map((row) => [
          timestamp(row.stay_week),
          row.remaining_demand.q10,
        ]),
      },
      {
        type: 'line',
        name: range,
        stack: 'remaining',
        symbol: 'none',
        lineStyle: { opacity: 0 },
        areaStyle: { color: colors.coral, opacity: 0.2 },
        itemStyle: { color: colors.coral },
        data: horizon.map((row) => [
          timestamp(row.stay_week),
          row.remaining_demand.q90 - row.remaining_demand.q10,
        ]),
      },
      {
        type: 'line',
        name: median,
        symbol: 'none',
        itemStyle: { color: colors.coral },
        data: horizon.map((row) => [
          timestamp(row.stay_week),
          row.remaining_demand.q50,
        ]),
        markLine: {
          symbol: 'none',
          label: { formatter: 'As of', position: 'insideEndTop' },
          lineStyle: { color: colors.muted, type: 'dashed' },
          data: [{ xAxis: cutoff }],
        },
        markArea: {
          silent: true,
          itemStyle: { color: colors.blue, opacity: 0.08 },
          label: {
            color: colors.muted,
            fontSize: 10,
            rotate: 90,
            position: 'insideTopLeft',
          },
          data: item.events.map((event) => [
            {
              name: event.name + ' · ' + event.source,
              xAxis: timestamp(event.start_date),
            },
            { xAxis: timestamp(event.end_date) + days },
          ]),
        },
      },
      {
        type: 'scatter',
        name: corrected,
        symbol: 'triangle',
        symbolSize: 8,
        itemStyle: { color: colors.red },
        data: rows
          .filter((row) => row.censoring_corrected)
          .map((row) => [timestamp(row.stay_week), row.reconstructed_demand]),
      },
    ],
  };
}

function sampleNote(point: ItemForecast['pickup_curve']['points'][number]) {
  const count = point.historical_sample_count;
  return (
    formatNumber(count) +
    (count === 1 ? ' comparable week' : ' comparable weeks') +
    (point.historical_reason ? ' · ' + point.historical_reason : '')
  );
}

/** Compares cumulative net bookings at identical revealed leads for the selected and historical stays. */
export function buildDemandPickupOption(
  pickup: ItemForecast['pickup_curve'],
  colors: DemandColors,
): ChartOption {
  const observed = 'Observed net bookings';
  const historical = 'Historical average';
  return {
    grid: { left: 8, right: 18, top: 55, bottom: 45, containLabel: true },
    legend: { type: 'scroll', top: 0 },
    xAxis: {
      type: 'category',
      name: 'Weeks before travel',
      nameLocation: 'middle',
      nameGap: 29,
      data: pickup.points.map((point) =>
        formatNumber(point.weeks_before_travel),
      ),
    },
    yAxis: {
      type: 'value',
      name: 'Bookings (units)',
      axisLabel: { formatter: (value: number) => formatNumber(value) },
    },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      formatter: (params) => {
        const first = Array.isArray(params) ? params[0] : params;
        const point = first && pickup.points[first.dataIndex];
        if (!point) return '';
        return [
          formatNumber(point.weeks_before_travel) + ' weeks before travel',
          observed + ': ' + formatNumber(point.observed_net_bookings),
          historical +
            ': ' +
            (point.historical_average == null
              ? '—'
              : formatNumber(point.historical_average, 1)),
          sampleNote(point),
        ].join('\n');
      },
    },
    series: [
      {
        type: 'line',
        name: observed,
        itemStyle: { color: colors.coral },
        data: pickup.points.map((point) => point.observed_net_bookings),
      },
      {
        type: 'line',
        name: historical,
        itemStyle: { color: colors.blue },
        lineStyle: { type: 'dashed' },
        data: pickup.points.map((point) => ({
          value: point.historical_average,
          tableNote: sampleNote(point),
        })),
      },
    ],
  };
}
