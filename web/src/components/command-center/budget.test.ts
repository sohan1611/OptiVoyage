import { describe, expect, it } from 'vitest';
import { parseBudget } from './budget';
describe('budget parser', () => {
  it.each([
    ['5 Cr', 50_000_000],
    ['250 L', 25_000_000],
    ['₹1,00,00,000', 10_000_000],
    ['25000000', 25_000_000],
    [' 2.5 cr ', 25_000_000],
    ['50 L', 5_000_000],
    ['25 Cr', 250_000_000],
    ['₹1,00,00,001.25', 10_000_001.25],
  ])('parses %s', (text, amount) => expect(parseBudget(text)).toBe(amount));
  it.each([
    '',
    'hello',
    '-5 Cr',
    'Infinity',
    '1e8',
    '4 Cr junk',
    '4,2,00000',
    '49 L',
    '25.1 Cr',
    '0',
    '5.0.0 Cr',
    '₹₹5 Cr',
  ])('rejects invalid or out-of-range input %s', (text) =>
    expect(() => parseBudget(text)).toThrow(),
  );
});
