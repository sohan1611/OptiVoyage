import { describe, expect, it } from 'vitest';
import type { BarSeriesOption, LineSeriesOption } from 'echarts/charts';
import { setPlatformAPI } from 'echarts/core';
import { modelMetrics } from '@/mocks/demand-fixtures';
import {
  buildBaselinesOption,
  buildCalibrationOption,
  buildSegmentsOption,
} from './model-options';
import { init } from './echarts';
import { buildChartTheme, demandColors } from './theme';

const colors = {
  coral: 'model-color',
  blue: 'baseline-color',
  muted: 'reference-color',
};
describe('model chart options', () => {
  it('provides three bars per WAPE group with the actual baseline values', () => {
    const option = buildBaselinesOption(modelMetrics, colors);
    const series = option.series as BarSeriesOption[];
    expect(series).toHaveLength(3);
    expect(series.map((bar) => bar.type)).toEqual(['bar', 'bar', 'bar']);
    expect(series.map((bar) => bar.data)).toEqual([[0.19], [0.27], [0.31]]);
    expect(series.map((bar) => bar.itemStyle?.color)).toEqual(
      Object.values(colors),
    );
  });
  it('includes an exact diagonal and a stacked, clipped ±5 point band', () => {
    const option = buildCalibrationOption(modelMetrics.calibration, colors);
    const series = option.series as LineSeriesOption[];
    expect(series.find((line) => line.name === 'Ideal')).toMatchObject({
      data: [
        [0, 0],
        [1, 1],
      ],
      smooth: false,
      lineStyle: { type: 'dashed' },
    });
    const lower = series.find((line) => line.name === 'Tolerance lower')!;
    const band = series.find((line) => line.name === '±5 points')!;
    expect(band).toMatchObject({
      stack: lower.stack,
      areaStyle: { color: colors.blue, opacity: 0.15 },
      smooth: false,
    });
    const base = lower.data as number[][];
    const widths = band.data as number[][];
    base.forEach(([nominal, floor], index) => {
      expect(floor).toBeCloseTo(Math.max(0, nominal! - 0.05));
      expect(floor! + widths[index]![1]!).toBeCloseTo(
        Math.min(1, nominal! + 0.05),
      );
    });
    expect(series.find((line) => line.name === 'Empirical')?.data).toEqual(
      modelMetrics.calibration.map((point) => [point.nominal, point.empirical]),
    );
  });
  it('compares WAPE and coverage for each segment', () => {
    const option = buildSegmentsOption(modelMetrics.by_lead, colors);
    expect(option.series).toEqual([
      expect.objectContaining({
        name: 'WAPE',
        data: [0.17, 0.19, 0.21000000000000002],
      }),
      expect.objectContaining({
        name: 'P10–P90 coverage',
        data: [0.81, 0.81, 0.81],
      }),
    ]);
  });
});

setPlatformAPI({ measureText: (text) => ({ width: text.length * 7 }) });
describe('model charts render', () => {
  it.each(['light', 'dark'] as const)(
    'renders SVG in %s at narrow and wide widths',
    (mode) => {
      const palette = demandColors(mode);
      for (const width of [280, 900]) {
        for (const option of [
          buildBaselinesOption(modelMetrics, palette),
          buildCalibrationOption(modelMetrics.calibration, palette),
          buildSegmentsOption(modelMetrics.by_dest_type, palette),
        ]) {
          const chart = init(null, buildChartTheme(mode), {
            renderer: 'svg',
            ssr: true,
            width,
            height: 300,
          });
          try {
            chart.setOption({ ...option, animation: false });
            const svg = chart.renderToSVGString();
            expect(svg).toContain('<svg');
            expect(svg).toContain('<path');
            expect(svg).not.toContain('NaN');
          } finally {
            chart.dispose();
          }
        }
      }
    },
  );
});
