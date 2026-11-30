import { formatINR, formatNumber, formatPct } from '@/lib/format';
import { describe, expect, it } from 'vitest';
import type {
  BarSeriesOption,
  CustomSeriesOption,
  LineSeriesOption,
} from 'echarts/charts';
import { setPlatformAPI } from 'echarts/core';
import { mockPlan } from '@/mocks/fixtures';
import { mockPricing, mockRisk, mockTiming } from '@/mocks/analysis-fixtures';
import {
  buildPriceResponseOption,
  buildRiskContributionsOption,
  buildRiskDistributionOption,
  buildTimingOption,
  recommendedTimingWeek,
} from './analysis-options';
import { buildChartTheme, demandColors } from './theme';
import { init } from './echarts';

const plan = mockPlan({ budget: 50_000_000 });
const report = mockRisk(plan, {
  plan_id: plan.plan_id,
  n_scenarios: 10000,
  seed: 42,
  stress_ids: [],
});
const curve = mockPricing(
  plan.lines[0]!.product_id,
  plan.lines[0]!.travel_week,
);
const timing = mockTiming(
  plan.lines[0]!.product_id,
  plan.lines[0]!.travel_week,
);
const colors = demandColors('light');
setPlatformAPI({ measureText: (text) => ({ width: text.length * 7 }) });

describe('risk and pricing chart options', () => {
  it('formats profit and cost as INR, demand as units, and availability as a percentage at every data index', () => {
    type Tooltip = {
      formatter: (
        params: { seriesName: string; value: number[]; dataIndex: number }[],
      ) => string;
    };
    const priceTooltip = buildPriceResponseOption(curve, colors)
      .tooltip as Tooltip;
    const priceText = priceTooltip.formatter([
      { seriesName: 'Expected profit', value: [3500, 1234567], dataIndex: 3 },
      { seriesName: 'Expected demand', value: [3500, 123.45], dataIndex: 3 },
    ]);
    expect(priceText).toContain(formatINR(1234567));
    expect(priceText).toContain(formatNumber(123.45, 1) + ' units');
    const timingTooltip = buildTimingOption(timing, colors).tooltip as Tooltip;
    const timingText = timingTooltip.formatter([
      { seriesName: 'Expected unit cost', value: [2, 3500], dataIndex: 2 },
      {
        seriesName: 'Availability probability',
        value: [2, 0.83],
        dataIndex: 2,
      },
    ]);
    expect(timingText).toContain(formatINR(3500));
    expect(timingText).toContain(formatPct(0.83));
  });
  it('uses actual INR bin edges and shades only the negative-P&L tail through negative VaR', () => {
    const series = (
      buildRiskDistributionOption(report, colors).series as CustomSeriesOption[]
    )[0]!;
    expect(series.data).toEqual(
      report.histogram.map((bin) => [bin.lo, bin.hi, bin.count]),
    );
    expect(series.markLine?.data).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ name: 'VaR₉₅', xAxis: -report.var_95 }),
        expect.objectContaining({
          name: 'Expected profit',
          xAxis: report.expected_profit,
        }),
      ]),
    );
    expect(series.markArea?.data).toEqual([
      [
        expect.objectContaining({
          xAxis: Math.min(...report.histogram.map((bin) => bin.lo)),
        }),
        { xAxis: -report.var_95 },
      ],
    ]);
    expect(series.markArea?.itemStyle?.color).toBe(colors.red);
  });
  it('sorts and limits line contributions to the top 15', () => {
    const series = (
      buildRiskContributionsOption(report, plan, colors)
        .series as BarSeriesOption[]
    )[0]!;
    expect(series.data).toEqual(
      [...report.contributions]
        .map((line) => line.cvar_contribution)
        .sort((a, b) => b - a)
        .slice(0, 15),
    );
    expect(series.data).toHaveLength(15);
  });
  it('marks optimal, current, market and cost prices exactly and uses a separate demand axis', () => {
    const option = buildPriceResponseOption(curve, colors);
    const series = option.series as LineSeriesOption[];
    expect(series[0]?.markLine?.data).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          name: 'Optimal price',
          xAxis: curve.optimal_price,
        }),
        expect.objectContaining({
          name: 'Current price',
          xAxis: curve.current_price,
        }),
        expect.objectContaining({
          name: 'Market rate',
          xAxis: curve.market_rate,
        }),
        expect.objectContaining({ name: 'Unit cost', xAxis: curve.unit_cost }),
        expect.objectContaining({
          name: 'Price floor',
          xAxis: curve.price_floor,
        }),
        expect.objectContaining({ name: 'Price cap', xAxis: curve.price_cap }),
      ]),
    );
    expect(series[0]?.markArea?.data).toEqual([
      [
        { name: 'Fitted price support', xAxis: curve.support_band?.min },
        { xAxis: curve.support_band?.max },
      ],
    ]);
    expect(option.series).toContainEqual(
      expect.objectContaining({
        name: 'Extrapolated price',
        symbol: 'triangle',
        data: curve.points
          .filter((point) => point.in_support === false)
          .map((point) => [point.price, point.expected_profit]),
      }),
    );
    expect(series[1]?.yAxisIndex).toBe(1);
    expect(series[1]?.data).toEqual(
      curve.points.map((point) => [point.price, point.expected_demand]),
    );
  });
  it('highlights week zero for buy-now and the best future expected-value week for wait', () => {
    expect(recommendedTimingWeek(timing)).toBe(0);
    const wait = {
      ...timing,
      recommendation: 'wait' as const,
      points: [
        {
          weeks_from_now: 0,
          expected_unit_cost: 100,
          availability_probability: 1,
          expected_value: 90,
        },
        {
          weeks_from_now: 1,
          expected_unit_cost: 90,
          availability_probability: 0.9,
          expected_value: 100,
        },
        {
          weeks_from_now: 2,
          expected_unit_cost: 95,
          availability_probability: 0.8,
          expected_value: 80,
        },
      ],
    };
    const series = (
      buildTimingOption(wait, colors).series as LineSeriesOption[]
    )[0]!;
    expect(recommendedTimingWeek(wait)).toBe(1);
    expect(series.markLine?.data).toEqual([{ xAxis: 1 }]);
    expect(series.markArea?.data).toEqual([
      [expect.objectContaining({ xAxis: 0.75 }), { xAxis: 1.25 }],
    ]);
  });
  it.each(['light', 'dark'] as const)(
    'renders all charts as valid SVG in %s mode',
    (mode) => {
      const palette = demandColors(mode);
      for (const option of [
        buildRiskDistributionOption(report, palette),
        buildRiskContributionsOption(report, plan, palette),
        buildPriceResponseOption(curve, palette),
        buildTimingOption(timing, palette),
      ]) {
        const chart = init(null, buildChartTheme(mode), {
          renderer: 'svg',
          ssr: true,
          width: 1000,
          height: 550,
        });
        try {
          chart.setOption({ ...option, animation: false });
          const svg = chart.renderToSVGString();
          expect(svg).toContain('<svg');
          expect(svg).toContain('<path');
          if (
            option.series &&
            (option.series as { name?: string }[])[0]?.name ===
              'P&L distribution'
          ) {
            expect(svg).toContain('VaR');
            expect(svg).toContain('CVaR');
            expect(svg).toContain('Expected profit');
          }
          expect(svg).not.toMatch(/NaN|Infinity/);
        } finally {
          chart.dispose();
        }
      }
    },
  );
});
