/** Parses rupees, lakh or crore notation and enforces the decision desk's INR limits. */
export function parseBudget(input: string): number {
  const match =
    /^\s*₹?\s*((?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?)\s*(cr|l)?\s*$/i.exec(
      input,
    );
  if (!match)
    throw new Error(
      'Enter rupees, lakh (L), or crore (Cr), for example 2.5 Cr.',
    );
  const amount =
    Number(match[1]!.replaceAll(',', '')) *
    (match[2]?.toLowerCase() === 'cr'
      ? 10_000_000
      : match[2]?.toLowerCase() === 'l'
        ? 100_000
        : 1);
  if (!Number.isFinite(amount) || amount < 5_000_000 || amount > 250_000_000)
    throw new Error('Budget must be between ₹50 L and ₹25 Cr.');
  return Math.round(amount * 100) / 100;
}
