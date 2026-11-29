import type { XAxisComponentOption } from 'echarts';
import { setPlatformAPI } from 'echarts/core';
import { describe, expect, it } from 'vitest';
import type {
  BarSeriesOption,
  LineSeriesOption,
  ScatterSeriesOption,
} from 'echarts/charts';
import { init } from './echarts';
import { buildChartTheme, demandColors } from './theme';
import {
  defaultBacktestRequest,
  mockBacktest,
} from '@/mocks/operations-fixtures';
import {
  buildNewsvendorScatterOption,
  buildPickupOption,
  buildStrategyBarsOption,
} from './operations-options';

const report = mockBacktest(defaultBacktestRequest);
const pickup = {
  weeks: [
    {
      lead: 0,
      bookings_on_hand: 120,
      expected_p25: 80,
      expected_p50: 100,
      expected_p75: 130,
      reforecast_demand: 125,
    },
    {
      lead: 1,
      bookings_on_hand: 50,
      expected_p25: 40,
      expected_p50: 55,
      expected_p75: 70,
      reforecast_demand: 60,
    },
  ],
};
describe('operations chart options', () => {
  it('groups one non-stacked series per strategy and aligns seasons, preserving gaps', () => {
    const incomplete = {
      ...report,
      results: report.results.filter(
        (row) =>
          !(row.strategy === 'oracle' && row.season === 'christmas_2024'),
      ),
    };
    const option = buildStrategyBarsOption(incomplete);
    const series = option.series as BarSeriesOption[];
    expect(series).toHaveLength(5);
    expect(series.every((entry) => entry.type === 'bar' && !entry.stack)).toBe(
      true,
    );
    expect(series.find((entry) => entry.name === 'OptiVoyage')?.data).toEqual(
      report.results
        .filter((row) => row.strategy === 'optivoyage')
        .map((row) => row.realized_profit),
    );
    expect(
      series.find(
        (entry) => entry.name === 'Oracle (hindsight, not deployable)',
      )?.data?.[1],
    ).toBeNull();
  });
  it('compares unsold cost in rupees with lost sales in units for every seasonal result', () => {
    const series = buildNewsvendorScatterOption(report)
      .series as ScatterSeriesOption[];
    expect(
      series.reduce((sum, entry) => sum + (entry.data?.length ?? 0), 0),
    ).toBe(report.results.length);
    expect(series[0]!.data?.[0]).toEqual({
      name: 'Diwali 2024',
      value: [
        report.results[0]!.unsold_cost,
        report.results[0]!.lost_sales_units,
      ],
    });
  });
  it('stacks only the P75 minus P25 band, sorts lead dates and marks the current week without leaking future bookings', () => {
    const option = buildPickupOption(
      pickup,
      '2027-03-29',
      '2027-03-22',
      demandColors('light'),
    );
    const series = option.series as LineSeriesOption[];
    const first = '2027-03-22';
    const second = '2027-03-29';
    expect(series[0]!.data).toEqual([
      [first, 40],
      [second, 80],
    ]);
    expect(series[1]!.data).toEqual([
      [first, 30],
      [second, 50],
    ]);
    expect(series[3]!.data).toEqual([
      [first, 50],
      [second, null],
    ]);
    expect(series[3]!.markLine?.data).toEqual([
      expect.objectContaining({ xAxis: first, name: 'Current week' }),
    ]);
    expect(pickup.weeks[0]!.lead).toBe(0);
  });
  it('shows only ordered simulation-week ticks after the first Step, using the shared date convention', () => {
    const option = buildPickupOption(
      {
        weeks: [
          { ...pickup.weeks[0]!, lead: 16 },
          { ...pickup.weeks[1]!, lead: 17 },
        ],
      },
      '2027-03-29',
      '2026-12-07',
      demandColors('light'),
    );
    const axis = option.xAxis as XAxisComponentOption;
    expect(axis.type).toBe('category');
    if (axis.type !== 'category')
      throw new Error('Pickup requires a weekly category axis');
    expect(axis.data).toEqual(['2026-11-30', '2026-12-07']);
    expect(axis.axisTick).toMatchObject({ interval: 0, alignWithLabel: true });
    expect(axis.axisLabel).toMatchObject({ interval: 0 });
    const formatter = axis.axisLabel?.formatter;
    expect(typeof formatter).toBe('function');
    if (typeof formatter !== 'function')
      throw new Error('Weekly labels require a date formatter');
    expect(
      ['2026-11-30', '2026-12-07'].map((week, index) =>
        formatter(week, index, undefined),
      ),
    ).toEqual(['30 Nov 2026', '07 Dec 2026']);
    for (const series of option.series as LineSeriesOption[]) {
      expect(
        series.data?.map((point) =>
          Array.isArray(point) ? point[0] : undefined,
        ),
      ).toEqual(['2026-11-30', '2026-12-07']);
    }
  });
  it.each(['light', 'dark'] as const)(
    'renders the charts as SVG in %s mode',
    (mode) => {
      setPlatformAPI({ measureText: (text) => ({ width: text.length * 7 }) });
      for (const option of [
        buildStrategyBarsOption(report),
        buildNewsvendorScatterOption(report),
        buildPickupOption(
          pickup,
          '2027-03-29',
          '2027-03-22',
          demandColors(mode),
        ),
      ]) {
        const chart = init(null, buildChartTheme(mode), {
          renderer: 'svg',
          ssr: true,
          width: 960,
          height: 400,
        });
        chart.setOption({ ...option, animation: false });
        const svg = chart.renderToSVGString();
        expect(svg).toContain('<svg');
        expect(svg).not.toMatch(/NaN|undefined/);
        chart.dispose();
      }
    },
  );
});
