import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { modelMetrics } from '@/mocks/demand-fixtures';
import { MetricTiles } from './metric-tiles';

describe('metric tiles', () => {
  it('calculates relative WAPE improvement and signed bias', () => {
    render(<MetricTiles metrics={modelMetrics} />);
    expect(screen.getByText('−30% vs seasonal naive')).toBeInTheDocument();
    expect(screen.getByText('+1.5%')).toBeInTheDocument();
    expect(screen.getByText('0.065')).toBeInTheDocument();
  });
  it.each([0.75, 0.8, 0.85])(
    'marks coverage %s as within tolerance',
    (coverage) => {
      render(
        <MetricTiles
          metrics={{ ...modelMetrics, coverage_p10_p90: coverage }}
        />,
      );
      expect(screen.getByText('Within 75–85% tolerance')).toHaveClass(
        'text-success',
      );
    },
  );
  it.each([0.749, 0.851])(
    'marks coverage %s as outside tolerance',
    (coverage) => {
      render(
        <MetricTiles
          metrics={{ ...modelMetrics, coverage_p10_p90: coverage }}
        />,
      );
      expect(screen.getByText('Outside 75–85% tolerance')).toHaveClass(
        'text-warning',
      );
    },
  );
  it('shows worse accuracy honestly and handles a zero baseline', () => {
    const { rerender } = render(
      <MetricTiles
        metrics={{
          ...modelMetrics,
          wape: 0.3,
          baseline_wape_seasonal_naive: 0.2,
          bias: -0.02,
        }}
      />,
    );
    expect(screen.getByText('+50% vs seasonal naive')).toBeInTheDocument();
    expect(screen.getByText('−2.0%')).toBeInTheDocument();
    rerender(
      <MetricTiles
        metrics={{ ...modelMetrics, baseline_wape_seasonal_naive: 0 }}
      />,
    );
    expect(
      screen.getByText('Seasonal naive comparison unavailable'),
    ).toBeInTheDocument();
  });
});
