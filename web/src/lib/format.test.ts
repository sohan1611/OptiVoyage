import { formatExactINR } from './format';
import { describe, it, expect } from 'vitest';
import { formatINR, formatNumber, formatPct, formatUnits } from './format';
describe('formatINR', () => {
  it.each([
    [0, '₹0'],
    [5200, '₹5,200'],
    [135000, '₹1.35 L'],
    [24000000, '₹2.40 Cr'],
    [50_000_000, '₹5.00 Cr'],
    [-120000, '−₹1.20 L'],
    [-5200, '−₹5,200'],
    [-0, '₹0'],
    [99_999.5, '₹1.00 L'],
    [9_999_999, '₹1.00 Cr'],
    [99_999_999, '₹10.00 Cr'],
    [9_999_499, '₹99.99 L'],
    [9_999_500, '₹1.00 Cr'],
    [1e7, '₹1.00 Cr'],
    [1e5, '₹1.00 L'],
    [99_999.4, '₹99,999'],
    [-99_999.5, '−₹1.00 L'],
    [-9_999_500, '−₹1.00 Cr'],
    [NaN, '—'],
    [Infinity, '—'],
    [-Infinity, '—'],
  ])('formats %s as %s', (value, expected) =>
    expect(formatINR(value)).toBe(expected),
  );
  it('uses full Indian grouping on request', () => {
    expect(formatINR(135000, { compact: false })).toBe('₹1,35,000');
    expect(formatINR(-99999999, { compact: false })).toBe('−₹9,99,99,999');
    expect(formatINR(5200.75, { compact: false, decimals: 2 })).toBe(
      '₹5,200.75',
    );
  });
  it('honors explicit decimal precision and promotion', () => {
    expect(formatINR(135000, { decimals: 1 })).toBe('₹1.4 L');
    expect(formatINR(9994999, { decimals: 0 })).toBe('₹1 Cr');
    expect(formatINR(12.25, { decimals: 2 })).toBe('₹12.25');
    expect(formatINR(-0.001)).toBe('₹0');
  });
});
describe('numeric and unit formatting', () => {
  it('groups and rounds numbers', () => {
    expect(formatNumber(1234567)).toBe('12,34,567');
    expect(formatNumber(-1234.56, 1)).toBe('−1,234.6');
    expect(formatNumber(0)).toBe('0');
  });
  it('formats fractions as percentages', () => {
    expect(formatPct(0.063)).toBe('6.3%');
    expect(formatPct(-0.063, 2)).toBe('−6.30%');
    expect(formatPct(0)).toBe('0.0%');
    expect(formatPct(1, 0)).toBe('100%');
  });
  it('keeps inventory unit labels explicit', () => {
    expect(formatUnits(120, 'room-nights')).toBe('120 room-nights');
    expect(formatUnits(5200, 'seats')).toBe('5,200 seats');
    expect(formatUnits(0, 'seats')).toBe('0 seats');
  });
  it.each([NaN, Infinity, -Infinity])(
    'handles non-finite %s consistently',
    (value) => {
      expect(formatNumber(value)).toBe('—');
      expect(formatPct(value)).toBe('—');
      expect(formatUnits(value, 'seats')).toBe('—');
    },
  );
});

describe('full INR amounts', () => {
  it.each([
    [0, '₹0'],
    [135000, '₹1,35,000'],
    [50000000, '₹5,00,00,000'],
    [5200.75, '₹5,200.75'],
    [-5200.5, '−₹5,200.50'],
  ] as const)('formats %s rupees', (value, expected) => {
    expect(formatExactINR(value)).toBe(expected);
  });
});
