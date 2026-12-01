import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { ThemeProvider } from '@/app/theme-provider';
import { legacyModelMetrics, modelMetrics } from '@/mocks/demand-fixtures';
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
      expect(screen.getAllByRole('img')).toHaveLength(3);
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
  it('shows comparable baseline differences, bias, and low-support guidance', async () => {
    openLab();
    const table = await screen.findByRole('table', {
      name: 'By decision lead',
    });
    const firstLead = within(
      within(table).getByRole('row', { name: /^4 weeks/ }),
    );
    expect(
      firstLead.getAllByRole('cell').map((cell) => cell.textContent),
    ).toEqual(['17.0%', '24.0%', '7.0 pp lower', '−1.0%', '81.0%', '480']);
    const destinations = within(
      screen.getByRole('table', { name: 'By destination type' }),
    );
    expect(destinations.getByText('1.0 pp higher')).toBeVisible();
    const island = within(destinations.getByRole('row', { name: /^island/ }));
    expect(island.getByText('Low support')).toHaveAccessibleDescription(
      /fewer than 200 rows/i,
    );
    expect(island.getByRole('cell', { name: '160' })).toBeVisible();
  });

  it('shows not evaluated for null hidden-demand metrics', async () => {
    server.use(
      http.get('*/api/v1/models/metrics', () =>
        HttpResponse.json({
          ...modelMetrics,
          unconstraining_recovery: null,
          unconstraining_wape: null,
          raw_bookings_wape: null,
        }),
      ),
    );
    openLab();
    expect(
      await screen.findAllByText('Not evaluated', { exact: true }),
    ).toHaveLength(3);
    expect(
      screen.getByText(
        'These metrics require a separate evaluation with known hidden demand.',
      ),
    ).toBeVisible();
  });

  it('shows remaining-demand calibration and lead results without a baseline', async () => {
    openLab();
    const demand = within(
      await screen.findByRole('region', { name: 'Demand still to come' }),
    );
    const strip = within(
      demand.getByRole('group', { name: 'Remaining-demand accuracy' }),
    );
    for (const [label, value] of [
      ['WAPE', '32.0%'],
      ['Bias', '1.5%'],
      ['P10–P90 coverage', '92.8%'],
      ['Rows', '15,840'],
    ] as const) {
      expect(strip.getByRole('region', { name: label })).toHaveTextContent(
        value,
      );
    }
    expect(
      demand.getByRole('img', {
        name: 'Remaining-demand nominal versus empirical calibration',
      }),
    ).toBeVisible();
    const table = within(
      demand.getByRole('table', { name: 'Remaining demand by decision lead' }),
    );
    expect(
      table.queryByRole('columnheader', { name: /seasonal-naive/i }),
    ).not.toBeInTheDocument();
    for (const [lead, wape] of [
      ['4', '58.4%'],
      ['8', '34.2%'],
      ['12', '27.9%'],
    ]) {
      expect(
        within(
          table.getByRole('row', { name: new RegExp(`^${lead} weeks`) }),
        ).getByRole('cell', { name: wape }),
      ).toBeVisible();
    }
    expect(
      demand.getByText(/rolling_origin_pickup\+direct_net_arrivals/),
    ).toBeVisible();
  });

  it('shows the API reason when remaining demand is unavailable', async () => {
    const reason = 'Decision-week on-books are missing.';
    server.use(
      http.get('*/api/v1/models/metrics', () =>
        HttpResponse.json({
          ...modelMetrics,
          remaining_demand: null,
          remaining_demand_unavailable_reason: reason,
        }),
      ),
    );
    openLab();
    const demand = within(
      await screen.findByRole('region', { name: 'Demand still to come' }),
    );
    expect(demand.getByRole('status')).toHaveTextContent(reason);
    expect(demand.queryByRole('group')).not.toBeInTheDocument();
  });

  it('uses placeholders for an older report without the new fields', async () => {
    server.use(
      http.get('*/api/v1/models/metrics', () =>
        HttpResponse.json(legacyModelMetrics),
      ),
    );
    openLab();
    const table = within(
      await screen.findByRole('table', { name: 'By decision lead' }),
    );
    const lead = within(table.getByRole('row', { name: /^4 weeks/ }));
    expect(lead.getAllByRole('cell').map((cell) => cell.textContent)).toEqual([
      '17.0%',
      '—',
      '—',
      '—',
      '81.0%',
      '480',
    ]);
    expect(
      screen.queryByText('Low support', { exact: true }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(
        'This report was generated without a point-in-time remaining-demand evaluation.',
      ),
    ).toBeVisible();
  });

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
