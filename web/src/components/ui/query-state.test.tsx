import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/api/client';
import { QueryState } from '@/components/demand/query-state';
import { AnalysisState } from '@/components/plan/analysis-state';
import { OptimizerError } from '@/components/optimizer/job-progress';
import { ErrorCard } from './error-card';
import { EmptyState } from './empty-state';

describe('shared view states', () => {
  it.each([
    ['query', QueryState],
    ['analysis', AnalysisState],
  ] as const)(
    'uses the same problem card for %s failures and retries',
    async (_, State) => {
      const retry = vi.fn();
      const error = new ApiError(503, {
        title: 'Service unavailable',
        detail: 'Please try again shortly.',
      });
      render(<State label="inventory" error={error} retry={retry} />);
      const alert = screen.getByRole('alert');
      expect(
        within(alert).getByRole('heading', { name: error.title }),
      ).toBeInTheDocument();
      expect(alert).toHaveTextContent(error.detail!);
      await userEvent.click(
        within(alert).getByRole('button', { name: 'Retry inventory' }),
      );
      expect(retry).toHaveBeenCalledOnce();
    },
  );
  it('shares the optimizer failure presentation and falls back to the error message when detail is absent', () => {
    const error = new ApiError(503, { title: 'Unavailable' });
    const view = render(<ErrorCard error={error} retry={() => undefined} />);
    const markup = screen.getByRole('alert').outerHTML;
    view.rerender(<OptimizerError error={error} retry={() => undefined} />);
    expect(screen.getByRole('alert').outerHTML).toBe(markup);
    expect(screen.getByRole('alert').querySelector('p')).toHaveTextContent(
      'Unavailable',
    );
  });
  it('reserves loading geometry and exposes an accessible loading status', () => {
    render(
      <QueryState
        error={null}
        retry={() => undefined}
        label="inventory"
        height={410}
      />,
    );
    const status = screen.getByRole('status', { name: 'Loading inventory' });
    expect(status.parentElement).toHaveStyle({ minHeight: '410px' });
    expect(status.querySelectorAll('[aria-hidden="true"]')).toHaveLength(2);
  });
  it('presents an empty result and its recovery action', async () => {
    const retry = vi.fn();
    render(
      <EmptyState title="No inventory" description="Broaden the filters.">
        <button onClick={retry}>Clear filters</button>
      </EmptyState>,
    );
    expect(screen.getByRole('status')).toHaveTextContent('No inventory');
    expect(screen.queryByText('Coming next')).not.toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'Clear filters' }),
    );
    expect(retry).toHaveBeenCalledOnce();
  });
});
