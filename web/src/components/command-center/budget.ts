import { formatExactINR, formatINRWithExact } from '@/lib/format';
import { MIN_BUDGET, MAX_BUDGET } from '@/lib/planning-preferences';

export const budgetLimitMessage = `Enter a budget between ${formatINRWithExact(MIN_BUDGET, { compact: true, decimals: 0 })} and ${formatINRWithExact(MAX_BUDGET, { compact: true, decimals: 0 })}.`;

/** Parses rupees, lakh or crore notation and enforces the decision desk's INR limits. */
export function parseBudget(input: string): number {
  const match =
    /^\s*₹?\s*((?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?)\s*(cr|l)?\s*$/i.exec(
      input,
    );
  if (!match)
    throw new Error(
      `Enter rupees, lakh (L), or crore (Cr), for example ${formatExactINR(25_000_000)}.`,
    );
  const amount =
    Number(match[1]!.replaceAll(',', '')) *
    (match[2]?.toLowerCase() === 'cr'
      ? 10_000_000
      : match[2]?.toLowerCase() === 'l'
        ? 100_000
        : 1);
  if (!Number.isFinite(amount) || amount < MIN_BUDGET || amount > MAX_BUDGET)
    throw new Error(budgetLimitMessage);
  return Math.round(amount * 100) / 100;
}

/** Validates a draft budget while preserving the last submitted value. */
export function validateBudget(input: string) {
  try {
    return { value: parseBudget(input), error: null };
  } catch (error) {
    return {
      value: null,
      error: error instanceof Error ? error.message : 'Enter a valid budget.',
    };
  }
}
