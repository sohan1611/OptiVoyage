import { describe, expect, it } from 'vitest';
import {
  budgetToSlider,
  sliderToBudget,
  MIN_BUDGET,
  MAX_BUDGET,
} from './budget';

describe('logarithmic budget slider', () => {
  it('covers both endpoints and places the geometric midpoint at the centre', () => {
    expect(sliderToBudget(0)).toBe(MIN_BUDGET);
    expect(sliderToBudget(1000)).toBe(MAX_BUDGET);
    expect(sliderToBudget(500)).toBe(
      Math.round(Math.sqrt(MIN_BUDGET * MAX_BUDGET)),
    );
    for (const budget of [MIN_BUDGET, 10_000_000, 50_000_000, MAX_BUDGET])
      expect(sliderToBudget(budgetToSlider(budget))).toBe(budget);
  });
});
