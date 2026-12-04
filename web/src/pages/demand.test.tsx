import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { ThemeProvider } from '@/app/theme-provider';
import type { EChartProps } from '@/components/charts/EChart';
import { useDemandStore } from '@/api/demand-store';
import { mockItemForecast } from '@/mocks/demand-fixtures';
import { server } from '@/mocks/node';
import { problem } from '@/mocks/handlers';
import { formatNumber } from '@/lib/format';
import DemandExplorer from './demand';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel, onEvents }: EChartProps) => (
    <div role="img" aria-label={ariaLabel}>
      {ariaLabel.includes('uncertainty') && (
        <button
          onClick={() =>
            onEvents?.click?.({ value: [Date.parse('2026-12-21'), 1200] })
          }
        >
          Click forecast week
        </button>
      )}
      {ariaLabel.includes('heatmap') && (
        <button onClick={() => onEvents?.click?.({ dataIndex: 7 * 18 + 4 })}>
          Click Dubai holiday cell
        </button>
      )}
    </div>
  ),
}));
function openExplorer() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={cache}>
      <ThemeProvider>
        <DemandExplorer />
      </ThemeProvider>
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  useDemandStore.setState({
    destinationId: 'goa',
    productId: undefined,
    driverWeek: undefined,
  });
  window.history.replaceState({}, '', '/app/demand');
});
describe('Demand Explorer', () => {
  it('shows provenance and cancellation data and explains when the selected week has no drivers', async () => {
    openExplorer();
    await screen.findByRole('img', { name: 'Demand provenance by stay week' });
    expect(
      screen.getByText('20 Nov 2026', { selector: 'time' }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Historical cancellation rate · 9.2%/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', {
        name: 'Booking pickup and comparable historical average',
      }),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByText('How to read this'));
    expect(
      screen.getByText(/Additional net bookings forecast after the cutoff/),
    ).toBeVisible();
    await userEvent.click(screen.getByText('Event sources'));
    expect(screen.getByText('Christmas · Simulated calendar')).toBeVisible();
    const fixture = mockItemForecast('goa-hotel_room')!;
    await userEvent.selectOptions(
      screen.getByLabelText('Inspect forecast week'),
      fixture.forecast.at(-1)!.stay_week,
    );
    await screen.findByText(
      'No local explanation is available for this forecast week.',
    );
    expect(
      screen.queryByRole('table', { name: 'Demand drivers' }),
    ).not.toBeInTheDocument();
  });
  it('shows Not available for a window without reconstructions', async () => {
    const fixture = mockItemForecast('goa-hotel_room')!;
    server.use(
      http.get('*/api/v1/forecasts/items/:product_id', () =>
        HttpResponse.json({
          ...fixture,
          series: fixture.series.map((row) => ({
            ...row,
            reconstructed_demand: null,
          })),
        }),
      ),
    );
    openExplorer();
    const note = await screen.findByRole('note', {
      name: 'Estimated unmet demand from sell-outs',
    });
    expect(note).toHaveTextContent(
      'Estimated unmet demand from sell-outs: Not available',
    );
    expect(note).toHaveTextContent(
      'Reconstruction available for 0 of 52 weeks',
    );
  });

  it('shows an empty state for a product without forecast observations', async () => {
    server.use(
      http.get('*/api/v1/forecasts/items/:product_id', ({ params }) =>
        HttpResponse.json({
          ...mockItemForecast(String(params.product_id)),
          forecast: [],
        }),
      ),
    );
    openExplorer();
    await screen.findByRole('heading', { name: 'No forecast observations' });
    expect(
      screen.queryByRole('status', { name: 'Loading item forecast' }),
    ).not.toBeInTheDocument();
  });
  it('loads a destination and product forecast, updates drivers on chart click and computes hidden demand over 52 weeks', async () => {
    const requests: string[] = [];
    server.use(
      http.get(
        '*/api/v1/forecasts/items/:product_id',
        ({ params, request }) => {
          requests.push(request.url);
          return HttpResponse.json(
            mockItemForecast(
              String(params.product_id),
              new URL(request.url).searchParams.get('driver_week') ?? undefined,
            ),
          );
        },
      ),
    );
    openExplorer();
    await screen.findByRole('heading', { name: 'Goa Coast · Deluxe' });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Dubai' }));
    await screen.findByRole('heading', { name: 'Dubai Grand · Deluxe' });
    await user.click(
      screen.getByRole('button', { name: 'Flight Delhi → DXB · Economy' }),
    );
    await screen.findByRole('heading', { name: 'Delhi → DXB · Economy' });
    const fixture = mockItemForecast('dubai-flight_block')!;
    const total = fixture.history
      .slice(-52)
      .reduce((sum, point) => sum + point.unconstrained - point.bookings, 0);
    expect(
      screen.getByRole('note', {
        name: 'Estimated unmet demand from sell-outs',
      }),
    ).toHaveTextContent(
      `Estimated unmet demand from sell-outs: ≈ ${formatNumber(total)} seats`,
    );
    await user.click(
      screen.getByRole('button', { name: 'Click forecast week' }),
    );
    await waitFor(() =>
      expect(requests.at(-1)).toContain('driver_week=2026-12-21'),
    );
    await waitFor(() =>
      expect(screen.getByLabelText('Inspect forecast week')).toHaveValue(
        '2026-12-21',
      ),
    );
    expect(screen.getByText('Artifact built')).toBeInTheDocument();
    expect(screen.getByText('09 Nov 2026', { selector: 'time' })).toBeVisible();
    expect(screen.getByText('16 Nov 2026', { selector: 'time' })).toBeVisible();
    expect(
      screen.getByRole('table', { name: 'Demand drivers' }),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Inspect forecast week'), {
      target: { value: '2027-01-04' },
    });
    await waitFor(() =>
      expect(requests.at(-1)).toContain('driver_week=2027-01-04'),
    );
  });
  it('selects a destination and travel week from the heatmap', async () => {
    openExplorer();
    await screen.findByRole('heading', { name: 'Goa Coast · Deluxe' });
    await userEvent.click(
      screen.getByRole('button', { name: 'Click Dubai holiday cell' }),
    );
    await screen.findByRole('heading', { name: 'Dubai Grand · Deluxe' });
    expect(screen.getByLabelText('Inspect forecast week')).toHaveValue(
      '2026-12-28',
    );
  });
  it('preselects a destination from a map link and supports drawer search and product selection', async () => {
    window.history.replaceState({}, '', '/app/demand?destination=manali');
    openExplorer();
    await screen.findByRole('heading', { name: 'Manali Grand · Deluxe' });
    await userEvent.click(
      screen.getByRole('button', { name: 'Choose destination and product' }),
    );
    const drawer = screen.getByRole('dialog', { name: 'Explore demand' });
    await userEvent.type(
      within(drawer).getByLabelText('Search destinations'),
      'Maldives',
    );
    expect(
      within(drawer).queryByRole('button', { name: 'Goa' }),
    ).not.toBeInTheDocument();
    await userEvent.click(
      within(drawer).getByRole('button', { name: 'Maldives' }),
    );
    await userEvent.click(
      await within(drawer).findByRole('button', {
        name: 'Flight Delhi → MLE · Economy',
      }),
    );
    await screen.findByRole('heading', { name: 'Delhi → MLE · Economy' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
  it('shows loading states and retries heatmap and forecast errors', async () => {
    server.use(
      http.get(
        '*/api/v1/forecasts/heatmap',
        () => problem(503, 'Demand unavailable', 'Try again.'),
        { once: true },
      ),
    );
    openExplorer();
    expect(
      screen.getByRole('status', { name: 'Loading heatmap' }),
    ).toBeInTheDocument();
    expect(await screen.findByRole('alert')).toHaveTextContent('Try again.');
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry heatmap' }),
    );
    await screen.findByRole('img', {
      name: 'Destination by travel week demand heatmap',
    });
    await screen.findByRole('heading', { name: 'Goa Coast · Deluxe' });
    server.use(
      http.get(
        '*/api/v1/forecasts/items/:product_id',
        () => problem(503, 'Forecast unavailable', 'Forecast retry.'),
        { once: true },
      ),
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Flight Delhi → GOI · Economy' }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Forecast retry.',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry item forecast' }),
    );
    await screen.findByRole('heading', { name: 'Delhi → GOI · Economy' });
  });
});
