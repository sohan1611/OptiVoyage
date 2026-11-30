import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import { formatExactINR, formatINR, formatINRWithExact } from '@/lib/format';
import { Amount } from './amount';

it('exposes exact rupees for compact INR by pointer and keyboard', async () => {
  render(<Amount value={135_214} />);
  const amount = screen.getByTitle('₹1,35,214');
  expect(amount).toHaveTextContent('₹1.35 L');
  await userEvent.tab();
  expect(amount).toHaveFocus();
  expect(amount).toHaveAccessibleDescription('Exact amount ₹1,35,214');
  expect(formatINRWithExact(135_214)).toBe('₹1.35 L (₹1,35,214)');
});

it('distinguishes negative INR, zero and missing values', () => {
  expect(formatINR(-135_214)).toBe('−₹1.35 L');
  expect(formatExactINR(-135_214.5)).toBe('−₹1,35,214.50');
  expect(formatExactINR(0)).toBe('₹0');
  expect(formatINR(null)).toBe('—');
});
