import { describe, expect, it } from 'vitest';
import { api, ApiError } from '@/api/client';
import { mockPlan, products } from './fixtures';
import { plans } from './optimizer-fixtures';
import {
  mockPricing,
  mockRisk,
  mockTiming,
  stressTests,
} from './analysis-fixtures';

const plan = mockPlan({ budget: 50_000_000 });
const request = {
  plan_id: plan.plan_id,
  n_scenarios: 10_000,
  seed: 42,
  stress_ids: [],
};

describe('risk and pricing fixtures', () => {
  it('reconciles bins, loss probability, mean profit, tail losses and contributions with plan spend', () => {
    const report = mockRisk(plan, request);
    expect(mockRisk(plan, request)).toEqual(report);
    expect(report.histogram.reduce((sum, bin) => sum + bin.count, 0)).toBe(
      10000,
    );
    expect(
      report.histogram.reduce(
        (sum, bin) => sum + (((bin.lo + bin.hi) / 2) * bin.count) / 10000,
        0,
      ),
    ).toBeCloseTo(plan.metrics.expected_profit);
    expect(
      report.histogram
        .filter((bin) => bin.hi <= 0)
        .reduce((sum, bin) => sum + bin.count / 10000, 0),
    ).toBeCloseTo(report.prob_loss);
    const tail = report.histogram.filter((bin) => bin.hi <= -report.var_95);
    expect(
      -tail.reduce((sum, bin) => sum + ((bin.lo + bin.hi) / 2) * bin.count, 0) /
        500,
    ).toBeCloseTo(report.cvar_95);
    expect(report.cvar_95 / plan.metrics.spend).toBeGreaterThanOrEqual(0.08);
    expect(report.cvar_95 / plan.metrics.spend).toBeLessThanOrEqual(0.15);
    expect(report.prob_loss).toBeGreaterThanOrEqual(0.03);
    expect(report.prob_loss).toBeLessThanOrEqual(0.12);
    expect(
      report.contributions.reduce(
        (sum, line) => sum + line.cvar_contribution,
        0,
      ),
    ).toBeCloseTo(report.cvar_95);
    expect(report.by_destination.reduce((sum, row) => sum + row.spend, 0)).toBe(
      plan.metrics.spend,
    );
    expect(
      report.by_destination.reduce((sum, row) => sum + row.expected_profit, 0),
    ).toBeCloseTo(report.expected_profit);
    expect(
      report.by_destination.reduce(
        (sum, row) => sum + row.cvar_contribution,
        0,
      ),
    ).toBeCloseTo(report.cvar_95);
  });
  it('degrades profit and raises downside for individual and combined stresses', () => {
    const baseline = mockRisk(plan, request);
    const stressed = mockRisk(plan, {
      ...request,
      stress_ids: stressTests.map((test) => test.stress_id),
    });
    expect(stressed.expected_profit).toBeLessThan(baseline.expected_profit);
    expect(stressed.cvar_95).toBeGreaterThan(baseline.cvar_95);
    expect(stressed.prob_loss).toBeGreaterThan(baseline.prob_loss);
    expect(stressed.stress_results).toHaveLength(stressTests.length);
    for (const result of stressed.stress_results) {
      expect(result.delta_profit).toBeLessThan(0);
      expect(result.expected_profit - baseline.expected_profit).toBeCloseTo(
        result.delta_profit,
      );
      expect(result.cvar_95).toBeGreaterThan(baseline.cvar_95);
    }
  });
  it('uses catalog and plan-line costs and marks the actual maximum-profit price', () => {
    plans.set(plan.plan_id, plan);
    const line = plan.lines[0]!;
    const curve = mockPricing(line.product_id, line.travel_week);
    expect(curve.unit_cost).toBe(line.unit_cost);
    expect(curve.current_price).toBe(line.selling_price);
    expect(
      curve.points.find((point) => point.price === curve.optimal_price)
        ?.expected_profit,
    ).toBe(
      Math.max(
        ...curve.points
          .filter((point) => point.within_guardrails)
          .map((point) => point.expected_profit),
      ),
    );
    expect(curve.points[0]!.expected_demand).toBeGreaterThan(
      curve.points.at(-1)!.expected_demand,
    );
    expect(
      mockTiming(products[0]!.product_id, '2027-01-04').recommendation,
    ).toBe('buy_now');
    expect(
      mockTiming(products[1]!.product_id, '2027-01-04').recommendation,
    ).toBe('wait');
  });
  it('validates risk and product-week requests through the typed client', async () => {
    plans.set(plan.plan_id, plan);
    expect((await api.simulateRisk(request)).plan_id).toBe(plan.plan_id);
    await expect(
      api.simulateRisk({ ...request, plan_id: 'missing' }),
    ).rejects.toMatchObject({ status: 404 });
    await expect(
      api.simulateRisk({ ...request, stress_ids: ['missing'] }),
    ).rejects.toMatchObject({ status: 404 });
    await expect(
      api.simulateRisk({ ...request, n_scenarios: 0 }),
    ).rejects.toBeInstanceOf(ApiError);
    await expect(
      api.simulateRisk({ ...request, seed: -1 }),
    ).rejects.toMatchObject({ status: 422 });
    await expect(
      api.pricingCurve('missing', '2026-11-30'),
    ).rejects.toMatchObject({ status: 404 });
    await expect(
      api.timingAnalysis(products[0]!.product_id, '2026-12-01'),
    ).rejects.toMatchObject({ status: 422 });
    await expect(
      api.pricingCurve(products[0]!.product_id, '2028-01-03'),
    ).rejects.toMatchObject({ status: 404 });
  });
});
