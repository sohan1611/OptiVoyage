import { describe, expect, it } from 'vitest';
import { itemForecasts } from '@/mocks/demand-fixtures';
import { chartData } from './chart-data';
import { buildFanChartOption } from './demand-options';
import { buildDemandProvenanceOption } from './demand-provenance-options';
import { estimatedUnmetDemand, eventAnnotations } from './demand-display';
import { demandColors } from './theme';

const item = itemForecasts[0]!;
const colors = demandColors('light');

describe('Demand chart display', () => {
  it('keeps the median and clamps crossed quantiles and negative demand for display', () => {
    const forecast = [
      {
        ...item.forecast[0]!,
        q05: -10,
        q10: 15,
        q50: 5,
        q75: -2,
        q90: 3,
        q95: -1,
      },
    ];
    const row = {
      ...item.series.at(-1)!,
      stay_week: forecast[0]!.stay_week,
      remaining_demand: {
        ...item.series.at(-1)!.remaining_demand,
        q10: 8,
        q50: -1,
        q90: -3,
      },
    };
    const edited = { ...item, forecast, series: [row] };
    const fan = chartData(
      buildFanChartOption(edited, { colors, asOf: item.as_of }),
    );
    const forecastRow = fan.rows.find(
      ([week]) => week?.value === forecast[0]!.stay_week,
    )!;
    for (const percentile of ['P10', 'P50', 'P90']) {
      expect(
        forecastRow[fan.headings.indexOf(percentile + ' (units)')]?.value,
      ).toBe(5);
    }
    expect(forecastRow[fan.headings.indexOf('P05–P95 (units)')]?.value).toBe(
      '0–5',
    );
    const provenance = chartData(buildDemandProvenanceOption(edited, colors));
    expect(
      provenance.rows[0]![
        provenance.headings.indexOf('Remaining demand P10–P90 (units)')
      ]?.value,
    ).toBe('0–0');
    expect(
      provenance.rows[0]![
        provenance.headings.indexOf('Remaining demand P50 (units)')
      ]?.value,
    ).toBe(0);
    expect(edited.forecast[0]!.q10).toBe(15);
    expect(row.remaining_demand.q50).toBe(-1);
  });

  it('clusters same and adjacent stay weeks and includes the exact event dates', () => {
    const event = (
      name: string,
      start_date: string,
      end_date = start_date,
    ) => ({ ...item.events[0]!, name, start_date, end_date });
    const { markers, detailsAt } = eventAnnotations(
      [
        event('Later holiday', '2026-12-21'),
        event('Weekend festival', '2026-11-28', '2026-11-29'),
        event('Winter market', '2026-12-01'),
        event('School break', '2026-11-23'),
      ],
      colors.muted,
    );
    expect(markers?.label).toMatchObject({ show: false });
    expect(markers?.data).toHaveLength(2);
    expect(detailsAt('2026-11-30')).toEqual([
      'School break · 2026-11-23 · Simulated calendar',
      'Weekend festival · 2026-11-28 to 2026-11-29 · Simulated calendar',
      'Winter market · 2026-12-01 · Simulated calendar',
    ]);
    expect(markers?.data?.[0]).toEqual([
      {
        name: expect.stringMatching(
          /School break · 2026-11-23.*\nWeekend festival · 2026-11-28 to 2026-11-29.*\nWinter market · 2026-12-01/,
        ) as unknown,
        xAxis: Date.parse('2026-11-23'),
      },
      { xAxis: Date.parse('2026-12-02') },
    ]);
    const hidden = [
      buildFanChartOption(item, {
        colors,
        asOf: item.as_of,
        showEvents: false,
      }),
      buildDemandProvenanceOption(item, colors, false),
    ];
    for (const option of hidden)
      expect(option.series).not.toContainEqual(
        expect.objectContaining({ markArea: expect.anything() as unknown }),
      );
  });
});

describe('Estimated unmet demand', () => {
  const completed = item.series.filter((row) => row.stay_week < '2026-11-16');
  const latest = completed.slice(-52);
  it('uses the most recent 52 completed weeks and reports the exact dates and coverage', () => {
    const series = item.series.map((row) => ({
      ...row,
      reconstructed_demand:
        row.stay_week === latest[0]?.stay_week
          ? row.observed_net_bookings + 35
          : row.stay_week === latest.at(-1)?.stay_week
            ? row.observed_net_bookings + 12
            : row.stay_week < latest[0]!.stay_week
              ? row.observed_net_bookings + 10_000
              : null,
    }));
    expect(estimatedUnmetDemand({ ...item, series: series.reverse() })).toEqual(
      {
        units: 47,
        firstWeek: latest[0]!.stay_week,
        lastWeek: latest.at(-1)!.stay_week,
        covered: 2,
        weeks: 52,
      },
    );
  });
  it('reports null instead of zero without a reconstruction', () => {
    const series = item.series.map((row) => ({
      ...row,
      reconstructed_demand: null,
    }));
    expect(estimatedUnmetDemand({ ...item, series })).toMatchObject({
      units: null,
      covered: 0,
      weeks: 52,
    });
  });
});
