import { use as registerECharts } from 'echarts/core';
import { MarkLineComponent } from 'echarts/components';
import type { ModelMetrics } from '@/api/types';
import { formatPct } from '@/lib/format';
import type { ChartOption } from './echarts';

registerECharts([MarkLineComponent]);

export type ModelColors = { coral: string; blue: string; muted: string };
const percentAxis = {
  type: 'value' as const,
  name: 'Rate (%)',
  min: 0,
  axisLabel: { formatter: (value: number) => formatPct(value, 0) },
};

/** Compares overall WAPE fractions with two baselines using three bars per group. */
export function buildBaselinesOption(
  metrics: ModelMetrics,
  colors: ModelColors,
): ChartOption {
  return {
    grid: { left: 8, right: 12, top: 65, bottom: 10, containLabel: true },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      valueFormatter: (value) => formatPct(Number(value)),
    },
    xAxis: { type: 'category', data: ['Overall WAPE'] },
    yAxis: percentAxis,
    series: [
      {
        name: 'Model',
        type: 'bar',
        data: [metrics.wape],
        itemStyle: { color: colors.coral },
      },
      {
        name: 'Seasonal naive',
        type: 'bar',
        data: [metrics.baseline_wape_seasonal_naive],
        itemStyle: { color: colors.blue },
      },
      {
        name: 'Moving average',
        type: 'bar',
        data: [metrics.baseline_wape_moving_average],
        itemStyle: { color: colors.muted },
      },
    ],
  };
}

/** Plots quantile fractions against the diagonal and a clipped five point tolerance band. */
export function buildCalibrationOption(
  points: ModelMetrics['calibration'],
  colors: ModelColors,
): ChartOption {
  const levels = [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1];
  return {
    grid: { left: 8, right: 16, top: 55, bottom: 45, containLabel: true },
    legend: {
      top: 0,
      type: 'scroll',
      data: ['Empirical', 'Ideal', '±5 points'],
    },
    xAxis: {
      ...percentAxis,
      max: 1,
      name: 'Nominal quantile',
      nameLocation: 'middle',
      nameGap: 32,
    },
    yAxis: { ...percentAxis, max: 1 },
    tooltip: {
      trigger: 'item',
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const value = point?.value;
        return Array.isArray(value)
          ? 'Nominal ' +
              formatPct(Number(value[0])) +
              '\nEmpirical ' +
              formatPct(Number(value[1]))
          : '';
      },
    },
    series: [
      {
        name: 'Tolerance lower',
        type: 'line',
        stack: 'tolerance',
        symbol: 'none',
        silent: true,
        smooth: false,
        lineStyle: { opacity: 0 },
        areaStyle: { opacity: 0 },
        tooltip: { show: false },
        data: levels.map((x) => [x, Math.max(0, x - 0.05)]),
      },
      {
        name: '±5 points',
        type: 'line',
        stack: 'tolerance',
        symbol: 'none',
        silent: true,
        smooth: false,
        lineStyle: { opacity: 0 },
        areaStyle: { color: colors.blue, opacity: 0.15 },
        tooltip: { show: false },
        data: levels.map((x) => [
          x,
          Math.min(1, x + 0.05) - Math.max(0, x - 0.05),
        ]),
      },
      {
        name: 'Ideal',
        type: 'line',
        symbol: 'none',
        silent: true,
        smooth: false,
        lineStyle: { color: colors.muted, type: 'dashed' },
        tooltip: { show: false },
        data: [
          [0, 0],
          [1, 1],
        ],
      },
      {
        name: 'Empirical',
        type: 'line',
        smooth: false,
        itemStyle: { color: colors.coral },
        data: [...points]
          .sort((a, b) => a.nominal - b.nominal)
          .map((point) => [point.nominal, point.empirical]),
      },
    ],
  };
}

/** Compares WAPE and interval coverage fractions within each evaluation segment. */
export function buildSegmentsOption(
  segments: ModelMetrics['by_lead'],
  colors: ModelColors,
): ChartOption {
  return {
    grid: { left: 8, right: 8, top: 48, bottom: 35, containLabel: true },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      valueFormatter: (value) => formatPct(Number(value)),
    },
    xAxis: {
      type: 'category',
      data: segments.map((segment) => segment.segment),
      axisLabel: { interval: 0, rotate: 25 },
    },
    yAxis: { ...percentAxis, max: 1 },
    series: [
      {
        name: 'WAPE',
        type: 'bar',
        itemStyle: { color: colors.coral },
        data: segments.map((segment) => segment.wape),
      },
      {
        name: 'P10–P90 coverage',
        type: 'bar',
        itemStyle: { color: colors.blue },
        data: segments.map((segment) => segment.coverage_p10_p90),
        markLine: {
          symbol: 'none',
          label: { show: false },
          lineStyle: { color: colors.muted, type: 'dashed' },
          data: [{ yAxis: 0.8 }],
        },
      },
    ],
  };
}
