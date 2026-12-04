import { describe, expect, it } from 'vitest';
import { itemForecasts } from '@/mocks/demand-fixtures';
import { chartData } from './chart-data';
import {
  buildDemandPickupOption,
  buildDemandProvenanceOption,
} from './demand-provenance-options';
import { demandColors } from './theme';

const item = itemForecasts[0]!;
const colors = demandColors('light');

describe('demand provenance charts', () => {
  it('plots the reported series, cutoff and correction markers with source and reasons', () => {
    const option = buildDemandProvenanceOption(item, colors);
    expect(option.legend).toMatchObject({
      data: [
        'Observed net bookings',
        'Reconstructed demand',
        'On-books inventory',
        'Remaining demand P10–P90',
        'Remaining demand P50',
        'Censoring corrected',
      ],
    });
    expect(option.series).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          name: 'Censoring corrected',
          symbol: 'triangle',
          data: item.series
            .filter((row) => row.censoring_corrected)
            .map((row) => [
              Date.parse(row.stay_week),
              row.reconstructed_demand,
            ]),
        }),
        expect.objectContaining({
          name: 'Remaining demand P50',
          data: item.series
            .filter((row) => row.reconstructed_demand == null)
            .map((row) => [
              Date.parse(row.stay_week),
              row.remaining_demand.q50,
            ]),
          markLine: expect.objectContaining({
            data: [{ xAxis: Date.parse(item.as_of) }],
          }) as unknown,
          markArea: expect.objectContaining({
            data: expect.arrayContaining([
              [
                expect.objectContaining({
                  name: expect.stringContaining(
                    'Christmas · 2026-12-25',
                  ) as string,
                }),
                expect.anything(),
              ],
            ]) as unknown,
          }) as unknown,
        }),
      ]),
    );
    const data = chartData(option);
    expect(data.headings).toContain('Remaining demand P10–P90 (units)');
    expect(data.rows.flat()).toContainEqual(
      expect.objectContaining({
        value: expect.stringContaining(
          'Censoring corrected. Completed stay sold out before travel.',
        ) as string,
      }),
    );
  });

  it('compares pickup at the same lead and carries unavailable-history reasons and sample counts into the table', () => {
    const option = buildDemandPickupOption(item.pickup_curve, colors);
    const data = chartData(option);
    expect(data.headings).toEqual([
      'Weeks before travel',
      'Observed net bookings (units)',
      'Historical average (units)',
    ]);
    expect(data.rows).toHaveLength(item.pickup_curve.points.length);
    expect(data.rows[0]?.[2]?.value).toBe(
      '— · 0 comparable weeks · No completed same-product stays cover this lead.',
    );
    const comparable = item.pickup_curve.points.at(-1)!;
    expect(data.rows.at(-1)?.[2]?.value).toContain(
      comparable.historical_sample_count + ' comparable weeks',
    );
  });
});
