import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { mockPlan, meta } from '@/mocks/fixtures';
import { formatExactINR } from '@/lib/format';
import { PrintPlan } from './print-plan';

describe('print buy plan', () => {
  it('includes the budget, as-of date, KPIs and all rows beyond the virtualization threshold', () => {
    const plan = mockPlan({ budget: 50_000_000 });
    const source = plan.lines[0]!;
    plan.lines = Array.from({ length: 150 }, (_, index) => ({
      ...source,
      line_id: 'print-' + index,
      product_name: 'Product ' + index,
    }));
    const view = render(<PrintPlan plan={plan} meta={meta} />);
    const print = screen.getByTestId('print-plan');
    expect(print.parentElement).toBe(document.body);
    expect(print).toHaveAttribute('aria-hidden', 'true');
    expect(print).toHaveTextContent(
      'Simulated data · small · as of 20 Nov 2026',
    );
    expect(print).toHaveTextContent(formatExactINR(plan.metrics.budget));
    expect(print).toHaveTextContent('Expected profit');
    expect(print).toHaveTextContent(
      formatExactINR(plan.metrics.expected_profit),
    );
    expect(print).toHaveTextContent('Tail loss (CVaR₉₅)');
    expect(print.querySelectorAll('tbody tr')).toHaveLength(150);
    expect(print).toHaveTextContent('Product 149');
    expect(print.querySelectorAll('thead th')).toHaveLength(11);
    view.unmount();
    expect(document.querySelector('.print-plan')).toBeNull();
  });
  it('prints an empty plan header with an explicit empty result', () => {
    const plan = mockPlan({ budget: 50_000_000 });
    render(<PrintPlan plan={{ ...plan, lines: [] }} meta={meta} />);
    expect(screen.getByTestId('print-plan')).toHaveTextContent(
      'No inventory fits this plan.',
    );
  });
});
