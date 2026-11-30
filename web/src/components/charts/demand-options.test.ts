import type { LineSeriesOption } from 'echarts/charts';
import { describe, expect, it } from 'vitest';
import {
  buildFanChartOption,
  buildHeatmapOption,
  clickedWeek,
  hiddenDemand,
} from './demand-options';
import {
  destinationBubbles,
  buildDestinationMapOption,
  destinationBounds,
} from './destination-map-options';
import { heatmap, itemForecasts } from '@/mocks/demand-fixtures';
import { meta } from '@/mocks/fixtures';
import { demandColors } from './theme';

const colors = {
  ...demandColors('light'),
  coral: 'coral-test',
  blue: 'blue-test',
  red: 'red-test',
  muted: 'muted-test',
  sequential: ['low', 'high'],
};
const item = itemForecasts[0]!;
describe('demand option builders', () => {
  it('builds two correctly stacked uncertainty bands, median, sold-out markers and event areas with supplied colours', () => {
    const option = buildFanChartOption(item, {
      colors,
      asOf: meta.dataset.as_of,
    });
    expect(option.series).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          name: 'P05–P95',
          stack: 'P05–P95',
          areaStyle: { color: colors.coral, opacity: 0.13 },
          data: item.forecast.map((p) => [
            Date.parse(p.stay_week),
            p.q95 - p.q05,
          ]),
        }),
        expect.objectContaining({
          name: 'P25–P75',
          stack: 'P25–P75',
          areaStyle: { color: colors.coral, opacity: 0.3 },
          data: item.forecast.map((p) => [
            Date.parse(p.stay_week),
            p.q75 - p.q25,
          ]),
        }),
        expect.objectContaining({
          name: 'P50',
          lineStyle: { color: colors.coral },
          data: item.forecast.map((p) => [Date.parse(p.stay_week), p.q50]),
        }),
        expect.objectContaining({
          name: 'P10',
          data: item.forecast.map((p) => [Date.parse(p.stay_week), p.q10]),
        }),
        expect.objectContaining({
          name: 'P90',
          data: item.forecast.map((p) => [Date.parse(p.stay_week), p.q90]),
        }),
        expect.objectContaining({
          name: 'Sold out',
          itemStyle: { color: colors.red },
          data: item.history
            .filter((p) => p.sold_out)
            .map((p) => [Date.parse(p.stay_week), p.bookings]),
        }),
        expect.objectContaining({
          name: 'Unconstrained demand',
          lineStyle: { color: colors.blue },
        }),
      ]),
    );
    const median = (option.series as LineSeriesOption[]).find(
      (s) => s.name === 'P50',
    )!;
    expect(median.markLine).toMatchObject({
      data: [{ xAxis: Date.parse(meta.dataset.as_of) }],
    });
    expect(median.markArea?.data).toContainEqual([
      expect.objectContaining({
        name: 'Christmas · Simulated calendar',
        xAxis: Date.parse('2026-12-25'),
      }),
      expect.objectContaining({ xAxis: Date.parse('2026-12-26') }),
    ]);
    expect(option.dataZoom).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          startValue: Date.parse(item.history.at(-26)!.stay_week),
          endValue: Date.parse(item.forecast.at(-1)!.stay_week),
        }),
      ]),
    );
    expect(hiddenDemand(item)).toBe(
      item.history
        .slice(-52)
        .reduce((sum, p) => sum + p.unconstrained - p.bookings, 0),
    );
    expect(clickedWeek({ value: [Date.parse('2026-12-21'), 500] })).toBe(
      '2026-12-21',
    );
    expect(clickedWeek({ value: ['bad-date'] })).toBeUndefined();
  });
  it('matches the heatmap axes, cell coordinates and colour domain to the data', () => {
    const option = buildHeatmapOption(heatmap, { colors });
    expect(option.xAxis).toMatchObject({ data: heatmap.weeks });
    expect(option.yAxis).toMatchObject({
      data: heatmap.destinations.map((d) => d.name),
    });
    expect(option.visualMap).toMatchObject({
      min: Math.min(...heatmap.cells.map((c) => c.p50)),
      max: Math.max(...heatmap.cells.map((c) => c.p50)),
      inRange: { color: colors.sequential },
    });
    expect(option.series).toEqual([
      expect.objectContaining({
        type: 'heatmap',
        data: heatmap.cells.map((c) => [
          heatmap.weeks.indexOf(c.week),
          heatmap.destinations.findIndex(
            (d) => d.destination_id === c.destination_id,
          ),
          c.p50,
        ]),
      }),
    ]);
  });
  it('derives bubble totals, coordinates, open offers and YoY from the implied prior-year total', () => {
    for (const bubble of destinationBubbles(heatmap)) {
      const cells = heatmap.cells.filter(
        (c) => c.destination_id === bubble.destinationId,
      );
      const destination = heatmap.destinations.find(
        (d) => d.destination_id === bubble.destinationId,
      )!;
      const total = cells.reduce((sum, c) => sum + c.p50, 0);
      const prior = cells.reduce(
        (sum, c) => sum + c.p50 / (1 + c.yoy_lift!),
        0,
      );
      expect(bubble.total).toBe(total);
      expect(bubble.lift).toBeCloseTo(total / prior - 1);
      expect(bubble.value).toEqual([
        destination.lon,
        destination.lat,
        total,
        bubble.lift,
      ]);
      expect(bubble.openOffers).toBe(destination.open_offer_count);
    }
    const option = buildDestinationMapOption(heatmap, colors);
    expect(option.geo).toMatchObject({ roam: true });
    const [[west, north], [east, south]] = destinationBounds(
      destinationBubbles(heatmap),
    )!;
    for (const destination of heatmap.destinations) {
      expect(destination.lon).toBeGreaterThan(west);
      expect(destination.lon).toBeLessThan(east);
      expect(destination.lat).toBeGreaterThan(south);
      expect(destination.lat).toBeLessThan(north);
    }
    expect(destinationBounds([])).toBeUndefined();
    expect(option.series).toEqual([
      expect.objectContaining({
        type: 'scatter',
        data: destinationBubbles(heatmap),
      }),
    ]);
    const missing = {
      ...heatmap,
      cells: heatmap.cells.map((c) => ({ ...c, yoy_lift: null })),
    };
    expect(destinationBubbles(missing).every((b) => b.lift === null)).toBe(
      true,
    );
  });
});
