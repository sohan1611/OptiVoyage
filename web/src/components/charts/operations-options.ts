import { format, parseISO } from 'date-fns';
import './analysis-runtime';
import type { BacktestReport, PickupSeries } from '@/api/types';
import { seasonName, strategyNames } from '@/components/proof/summary';
import { formatINR, formatINRWithExact, formatNumber } from '@/lib/format';
import type { ChartOption } from './echarts';
import type { demandColors } from './theme';

type Colors = ReturnType<typeof demandColors>;
const timestamp = (week: string) => Date.parse(week + 'T00:00:00Z');

/** Groups seasonal realized profit in INR by strategy, leaving missing observations empty. */
export function buildStrategyBarsOption(report: BacktestReport): ChartOption {
  const seasons = [...new Set(report.results.map((row) => row.season))];
  const strategies = [...new Set(report.results.map((row) => row.strategy))];
  return {
    grid: { left: 8, right: 20, top: 80, bottom: 60, containLabel: true },
    legend: { type: 'scroll', top: 0 },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      valueFormatter: (value) =>
        value == null ? '—' : formatINRWithExact(Number(value)),
    },
    xAxis: {
      type: 'category',
      data: seasons.map(seasonName),
      axisLabel: { rotate: 20 },
    },
    yAxis: {
      type: 'value',
      name: 'Realized profit (INR)',
      axisLabel: { formatter: (value: number) => formatINR(value) },
    },
    series: strategies.map((strategy) => ({
      type: 'bar',
      name: strategyNames[strategy],
      emphasis: { focus: 'series' },
      data: seasons.map(
        (season) =>
          report.results.find(
            (row) => row.season === season && row.strategy === strategy,
          )?.realized_profit ?? null,
      ),
    })),
  };
}

/** Compares the cost of overbuying in INR with missed demand in units for each season and strategy. */
export function buildNewsvendorScatterOption(
  report: BacktestReport,
): ChartOption {
  return {
    grid: { left: 8, right: 24, top: 70, bottom: 52, containLabel: true },
    legend: { type: 'scroll', top: 0 },
    xAxis: {
      type: 'value',
      name: 'Realized unsold inventory cost (INR)',
      nameLocation: 'middle',
      nameGap: 32,
      axisLabel: { formatter: (value: number) => formatINR(value) },
    },
    yAxis: {
      type: 'value',
      name: 'Lost sales (units)',
      axisLabel: { formatter: (value: number) => formatNumber(value) },
    },
    tooltip: {
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const value = point?.value;
        return Array.isArray(value)
          ? `${point?.seriesName} · ${point?.name}\nRealized unsold inventory cost: ${formatINRWithExact(Number(value[0]))}\nLost sales: ${formatNumber(Number(value[1]))} units`
          : '';
      },
    },
    series: [...new Set(report.results.map((row) => row.strategy))].map(
      (strategy) => ({
        type: 'scatter',
        name: strategyNames[strategy],
        symbolSize: strategy === 'optivoyage' ? 14 : 9,
        data: report.results
          .filter((row) => row.strategy === strategy)
          .map((row) => ({
            name: seasonName(row.season),
            value: [row.unsold_cost, row.lost_sales_units],
          })),
      }),
    ),
  };
}

/** Plots cumulative bookings and P25–P75 uncertainty in units, converting lead weeks to UTC calendar dates. */
export function buildPickupOption(
  pickup: PickupSeries,
  travelWeek: string,
  currentWeek: string,
  colors: Colors,
): ChartOption {
  const points = [...pickup.weeks].sort((a, b) => b.lead - a.lead);
  const date = (lead: number) => timestamp(travelWeek) - lead * 604800000;
  const week = (lead: number) =>
    new Date(date(lead)).toISOString().slice(0, 10);
  const first = Math.min(
    timestamp(currentWeek),
    ...points.map((point) => date(point.lead)),
  );
  const last = Math.max(
    timestamp(currentWeek),
    ...points.map((point) => date(point.lead)),
  );
  const weeks = Array.from(
    { length: Math.round((last - first) / 604800000) + 1 },
    (_, index) =>
      new Date(first + index * 604800000).toISOString().slice(0, 10),
  );
  const values = (key: keyof PickupSeries['weeks'][number]) =>
    points.map((point) => [
      week(point.lead),
      date(point.lead) <= timestamp(currentWeek) ? point[key] : null,
    ]);
  return {
    grid: { left: 8, right: 24, top: 70, bottom: 90, containLabel: true },
    legend: {
      type: 'scroll',
      data: ['P25–P75', 'P50', 'Bookings on hand', 'Re-forecast'],
      top: 0,
    },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params];
        const index = list[0]?.dataIndex;
        const point = index === undefined ? undefined : points[index];
        return point
          ? `P25: ${formatNumber(point.expected_p25)} · P50: ${formatNumber(point.expected_p50)} · P75: ${formatNumber(point.expected_p75)}\nBookings: ${formatNumber(point.bookings_on_hand)} · Re-forecast: ${formatNumber(point.reforecast_demand)}`
          : '';
      },
    },
    xAxis: {
      type: 'category',
      data: weeks,
      boundaryGap: false,
      axisTick: { interval: 0, alignWithLabel: true },
      axisLabel: {
        interval: 0,
        rotate: 45,
        formatter: (value: string) => format(parseISO(value), 'dd MMM yyyy'),
      },
    },
    yAxis: {
      type: 'value',
      name: 'Bookings (units)',
      axisLabel: { formatter: (value: number) => formatNumber(value) },
    },
    series: [
      {
        name: 'P25 base',
        type: 'line',
        stack: 'band',
        symbol: 'none',
        silent: true,
        lineStyle: { opacity: 0 },
        areaStyle: { opacity: 0 },
        tooltip: { show: false },
        data: points.map((point) => [week(point.lead), point.expected_p25]),
      },
      {
        name: 'P25–P75',
        type: 'line',
        stack: 'band',
        symbol: 'none',
        lineStyle: { opacity: 0 },
        areaStyle: { color: colors.blue, opacity: 0.2 },
        tooltip: { show: false },
        data: points.map((point) => [
          week(point.lead),
          point.expected_p75 - point.expected_p25,
        ]),
      },
      {
        name: 'P50',
        type: 'line',
        symbol: 'none',
        smooth: false,
        lineStyle: { color: colors.blue, type: 'dashed' },
        data: points.map((point) => [week(point.lead), point.expected_p50]),
      },
      {
        name: 'Bookings on hand',
        type: 'line',
        smooth: false,
        itemStyle: { color: colors.coral },
        data: values('bookings_on_hand'),
        markLine: {
          symbol: 'none',
          data: [
            {
              xAxis: currentWeek,
              name: 'Current week',
              label: { formatter: 'Current week' },
            },
          ],
        },
      },
      {
        name: 'Re-forecast',
        type: 'line',
        symbol: 'none',
        smooth: false,
        lineStyle: { color: colors.red, type: 'dotted' },
        data: values('reforecast_demand'),
      },
    ],
  };
}
