import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { ThemeProvider } from '@/app/theme-provider';
import { modelMetrics } from '@/mocks/demand-fixtures';
import { server } from '@/mocks/node';
import { problem } from '@/mocks/handlers';
import ModelLab from './model-lab';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openLab(mode = 'light') {
  window.localStorage.setItem('optivoyage-theme', mode);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={cache}>
      <ThemeProvider>
        <ModelLab />
      </ThemeProvider>
    </QueryClientProvider>,
  );
}
describe('Model Lab', () => {
  it.each(['light', 'dark'])(
    'shows evaluations and segment tables in %s mode',
    async (mode) => {
      openLab(mode);
      expect(
        await screen.findByText('−30% vs seasonal naive'),
      ).toBeInTheDocument();
      expect(document.documentElement.classList.contains('dark')).toBe(
        mode === 'dark',
      );
      expect(screen.getAllByRole('img')).toHaveLength(2);
      expect(screen.getByText(/97%/)).toHaveTextContent(
        'of censored demand recovered',
      );
      expect(
        screen.getByText('Reconstruction WAPE').nextElementSibling,
      ).toHaveTextContent('8.0%');
      expect(
        screen.getByText('Raw bookings WAPE').nextElementSibling,
      ).toHaveTextContent('21.0%');
      expect(screen.getByText(modelMetrics.model.name)).toBeInTheDocument();
      expect(screen.getByText('19 Nov 2026')).toBeInTheDocument();
      expect(screen.getByRole('note')).toHaveTextContent('Simulated data');
      expect(
        screen.getByRole('radio', { name: 'Table: By decision lead' }),
      ).toHaveAttribute('aria-checked', 'true');
      const table = screen.getByRole('table', { name: 'By decision lead' });
      expect(within(table).getAllByRole('row')).toHaveLength(4);
      expect(within(table).getAllByText('81.0%')).toHaveLength(3);
      expect(
        within(
          screen.getByRole('table', { name: 'By destination type' }),
        ).getAllByRole('row'),
      ).toHaveLength(6);
      await userEvent.click(
        screen.getByRole('radio', { name: 'Chart: By decision lead' }),
      );
      expect(
        screen.queryByRole('table', { name: 'By decision lead' }),
      ).not.toBeInTheDocument();
      expect(
        screen.getByRole('img', { name: /By decision lead: WAPE/ }),
      ).toBeVisible();
    },
  );
  it('shows loading, error and retry states', async () => {
    server.use(
      http.get(
        '*/api/v1/models/metrics',
        () => problem(503, 'Unavailable', 'Metrics retry.'),
        { once: true },
      ),
    );
    openLab();
    expect(
      screen.getByRole('status', { name: 'Loading model metrics' }),
    ).toBeInTheDocument();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Metrics retry.',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry model metrics' }),
    );
    expect(
      await screen.findByText('−30% vs seasonal naive'),
    ).toBeInTheDocument();
  });
  it('handles missing calibration and segment observations', async () => {
    server.use(
      http.get('*/api/v1/models/metrics', () =>
        HttpResponse.json({
          ...modelMetrics,
          calibration: [],
          by_lead: [],
          by_dest_type: [],
        }),
      ),
    );
    openLab();
    expect(
      await screen.findByText(
        'No calibration observations available. Review the overall metrics or inspect a product forecast in Demand Explorer.',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText(
        'No segment observations available. Review the overall forecast metrics or inspect a product in Demand Explorer.',
      ),
    ).toHaveLength(2);
  });
});
