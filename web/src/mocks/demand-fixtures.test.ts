import { describe, expect, it } from 'vitest';
import {
  heatmap,
  itemForecasts,
  modelMetrics,
  opportunities,
} from './demand-fixtures';
import { products } from './fixtures';

describe('demand fixtures', () => {
  it('covers every product with uncensored demand above bookings and ordered quantiles', () => {
    expect(itemForecasts.map((f) => f.product.product_id)).toEqual(
      products.map((p) => p.product_id),
    );
    for (const item of itemForecasts) {
      expect(item.history).toHaveLength(100);
      expect(item.forecast).toHaveLength(18);
      expect(item.history.some((p) => p.sold_out)).toBe(true);
      expect(item.drivers).toHaveLength(5);
      expect(item.drivers.some((d) => d.contribution < 0)).toBe(true);
      expect(item.drivers.some((d) => d.contribution > 0)).toBe(true);
      for (const point of item.history)
        expect(point.unconstrained).toBeGreaterThanOrEqual(point.bookings);
      for (const point of item.forecast) {
        const quantiles = [
          point.q05,
          point.q10,
          point.q25,
          point.q50,
          point.q75,
          point.q90,
          point.q95,
        ];
        expect(quantiles).toEqual([...quantiles].sort((a, b) => a - b));
      }
    }
  });
  it('covers every destination and week once and sums the corresponding item quantiles', () => {
    expect(heatmap.destinations).toHaveLength(12);
    expect(heatmap.weeks).toHaveLength(18);
    expect(
      new Set(heatmap.cells.map((c) => `${c.destination_id}/${c.week}`)).size,
    ).toBe(12 * 18);
    expect(heatmap.cells).toHaveLength(12 * 18);
    for (const destination of heatmap.destinations)
      for (const [i, week] of heatmap.weeks.entries()) {
        const cell = heatmap.cells.find(
          (c) =>
            c.destination_id === destination.destination_id && c.week === week,
        )!;
        const items = itemForecasts.filter(
          (f) => f.product.destination_id === destination.destination_id,
        );
        expect(cell.p50).toBe(
          items.reduce((sum, f) => sum + f.forecast[i]!.q50, 0),
        );
        expect(cell.p10).toBeLessThanOrEqual(cell.p50);
        expect(cell.p90).toBeGreaterThanOrEqual(cell.p50);
        expect(cell.yoy_lift).toBeGreaterThanOrEqual(-0.15);
        expect(cell.yoy_lift).toBeLessThanOrEqual(0.45);
      }
  });
  it('places events and destination seasonality in the right travel weeks', () => {
    const cell = (id: string, week: string) =>
      heatmap.cells.find((c) => c.destination_id === id && c.week === week)!;
    expect(cell('goa', '2026-12-21').event).toBe('Christmas');
    expect(cell('goa', '2026-12-28').event).toBe('Sunburn Festival');
    expect(cell('dubai', '2026-12-28').event).toBe('New Year');
    expect(cell('dubai', '2026-12-07').event).toBe('Dubai Shopping Festival');
    for (const id of ['goa', 'dubai'])
      expect(cell(id, '2026-12-28').p50).toBeGreaterThan(
        cell(id, '2026-11-30').p50 * 1.4,
      );
    expect(cell('manali', '2027-01-25').p50).toBeLessThan(
      cell('manali', '2027-01-11').p50,
    );
    expect(
      new Set(
        heatmap.cells
          .filter((c) => c.destination_id === 'maldives')
          .map((c) => c.p50),
      ).size,
    ).toBe(1);
  });
  it('provides sixty unique ranked opportunities and the calibrated model metrics', () => {
    expect(opportunities).toHaveLength(60);
    expect(new Set(opportunities.map((o) => o.item_id)).size).toBe(60);
    expect(opportunities.map((o) => o.score)).toEqual(
      opportunities.map((o) => o.score).sort((a, b) => b - a),
    );
    expect(modelMetrics).toMatchObject({
      wape: 0.19,
      baseline_wape_seasonal_naive: 0.27,
      baseline_wape_moving_average: 0.31,
      coverage_p10_p90: 0.81,
      unconstraining_recovery: 0.97,
      unconstraining_wape: 0.08,
      raw_bookings_wape: 0.21,
    });
    expect(modelMetrics.calibration).toHaveLength(7);
    expect(modelMetrics.by_lead.map((s) => s.segment)).toEqual([
      'lead 4',
      'lead 8',
      'lead 12',
    ]);
    expect(modelMetrics.by_dest_type).toHaveLength(5);
  });
});
