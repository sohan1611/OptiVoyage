import { describe, expect, it } from 'vitest';
import type { PlanInput } from '@/api/types';
import { destinations, meta, mockPlan, products } from './fixtures';

describe('deterministic plan fixtures', () => {
  it.each([5_000_000, 10_000_000, 25_000_000, 50_000_000, 250_000_000])(
    'keeps all spending within INR %i and reconciles metrics and slices',
    (budget) => {
      const plan = mockPlan({ budget });
      const sum = plan.lines.reduce((total, line) => total + line.spend, 0);
      expect(sum).toBeGreaterThan(0);
      expect(sum).toBeLessThanOrEqual(budget);
      expect(plan.lines.length).toBeGreaterThanOrEqual(30);
      expect(plan.lines.length).toBeLessThanOrEqual(60);
      expect(plan.metrics.spend).toBe(sum);
      expect(plan.metrics.lines).toBe(plan.lines.length);
      expect(plan.metrics.units_bought).toBe(
        plan.lines.reduce((total, line) => total + line.quantity, 0),
      );
      expect(plan.metrics.expected_revenue - plan.metrics.spend).toBeCloseTo(
        plan.metrics.expected_profit,
      );
      expect(plan.metrics.expected_sell_through).toBeCloseTo(
        plan.metrics.expected_units_sold / plan.metrics.units_bought,
      );
      for (const slices of Object.values(plan.allocation)) {
        expect(slices.reduce((total, slice) => total + slice.spend, 0)).toBe(
          sum,
        );
        expect(slices.reduce((total, slice) => total + slice.units, 0)).toBe(
          plan.metrics.units_bought,
        );
        expect(
          slices.reduce((total, slice) => total + slice.expected_profit, 0),
        ).toBeCloseTo(plan.metrics.expected_profit);
      }
      for (const line of plan.lines) {
        expect(line.spend).toBe(line.quantity * line.unit_cost);
        expect(line.quantity % line.lot_size).toBe(0);
        expect(line.unit_cost).toBeGreaterThanOrEqual(2500);
        expect(line.unit_cost).toBeLessThanOrEqual(40000);
        const margin = 1 - line.unit_cost / line.selling_price;
        expect(margin).toBeGreaterThanOrEqual(0.1498);
        expect(margin).toBeLessThanOrEqual(0.3502);
        expect(line.sell_through_probability).toBeGreaterThanOrEqual(0.55);
        expect(line.sell_through_probability).toBeLessThanOrEqual(0.95);
        expect(line.demand_p10).toBeLessThanOrEqual(line.demand_p50);
        expect(line.demand_p50).toBeLessThanOrEqual(line.demand_p90);
        expect(
          line.travel_week >= meta.dataset.horizon_start &&
            line.travel_week <= meta.dataset.horizon_end,
        ).toBe(true);
        const product = products.find(
          (product) => product.product_id === line.product_id,
        )!;
        expect(line.unit_cost).toBe(product.base_rate);
        expect(line.supplier_id).toBe(product.supplier_id);
        expect(line.quantity).toBeLessThanOrEqual(product.capacity);
      }
    },
  );
  it.each([0.25, 0.1, 1 / 12])(
    'respects a destination share of %f against actual spend',
    (share) => {
      const plan = mockPlan({
        budget: 50_000_000,
        max_destination_share: share,
      });
      for (const slice of plan.allocation.by_destination)
        expect(slice.spend).toBeLessThanOrEqual(
          plan.metrics.spend * share + 0.01,
        );
    },
  );
  it('is deterministic including IDs, defaults, filter order and timestamps', () => {
    const request: PlanInput = {
      budget: 50_000_000,
      destination_ids: ['goa', 'jaipur', 'udaipur', 'manali'],
    };
    expect(mockPlan(request)).toEqual(mockPlan(request));
    expect(mockPlan(request)).toEqual(
      mockPlan({
        ...request,
        destination_ids: [...request.destination_ids!].reverse(),
      }),
    );
    expect(mockPlan({ budget: 50_000_000 })).toEqual(
      mockPlan({ budget: 50_000_000, mode: 'fast', alpha: 0.95 }),
    );
  });
  it('increases spending as the budget grows', () => {
    const spending = [
      5_000_000, 10_000_000, 25_000_000, 50_000_000, 100_000_000, 250_000_000,
    ].map((budget) => mockPlan({ budget }).metrics.spend);
    for (let index = 1; index < spending.length; index++)
      expect(spending[index]).toBeGreaterThan(spending[index - 1]!);
  });
  it('honors destination, product kind and horizon filters', () => {
    const plan = mockPlan({
      budget: 25_000_000,
      destination_ids: ['goa', 'jaipur', 'udaipur', 'manali'],
      kinds: ['hotel_room'],
      max_supplier_share: 0.3,
      horizon_start: '2026-11-30',
      horizon_end: '2027-03-29',
    });
    expect(plan.lines.length).toBeGreaterThan(0);
    expect(
      plan.lines.every(
        (line) =>
          ['goa', 'jaipur', 'udaipur', 'manali'].includes(
            line.destination_id,
          ) && line.kind === 'hotel_room',
      ),
    ).toBe(true);
    expect(
      mockPlan({ budget: 25_000_000, horizon_start: '2027-04-05' }).lines,
    ).toEqual([]);
  });
  it('returns an empty plan for infeasible concentration constraints', () => {
    expect(
      mockPlan({ budget: 50_000_000, max_destination_share: 0.01 }).lines,
    ).toEqual([]);
    expect(
      mockPlan({ budget: 50_000_000, destination_ids: [] }).metrics.spend,
    ).toBe(0);
  });
  it('keeps dataset counts consistent with the catalog', () => {
    expect(destinations).toHaveLength(meta.counts.destinations);
    expect(
      products.filter((product) => product.kind === 'hotel_room'),
    ).toHaveLength(meta.counts.hotel_products);
    expect(
      products.filter((product) => product.kind === 'flight_block'),
    ).toHaveLength(meta.counts.flight_products);
    expect(new Set(products.map((product) => product.supplier_id)).size).toBe(
      meta.counts.suppliers,
    );
  });
});
