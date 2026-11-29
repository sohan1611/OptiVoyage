import { MIN_BUDGET, MAX_BUDGET } from '@/lib/planning-preferences';

export { MIN_BUDGET, MAX_BUDGET };

/** Maps a 0–1000 slider position to rounded INR on a logarithmic budget scale. */
export function sliderToBudget(position: number): number {
  return Math.round(
    MIN_BUDGET * (MAX_BUDGET / MIN_BUDGET) ** (position / 1000),
  );
}
export function budgetToSlider(budget: number): number {
  return (
    (Math.log(budget / MIN_BUDGET) / Math.log(MAX_BUDGET / MIN_BUDGET)) * 1000
  );
}
