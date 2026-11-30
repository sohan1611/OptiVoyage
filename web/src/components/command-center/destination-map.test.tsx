import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';
import { ThemeProvider } from '@/app/theme-provider';
import type { EChartProps } from '@/components/charts/EChart';
import { DestinationMap } from './destination-map';
import { router } from '@/app/router';
import { heatmap } from '@/mocks/demand-fixtures';
import { destinationBubbles } from '@/components/charts/destination-map-options';
import { formatNumber } from '@/lib/format';
import { server } from '@/mocks/node';
import { http, HttpResponse } from 'msw';
import { problem } from '@/mocks/handlers';
vi.mock('@/app/router', () => ({ router: { navigate: vi.fn() } }));
vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ onEvents, ariaLabel, option }: EChartProps) => (
    <div role="img" aria-label={ariaLabel}>
      <button
        onClick={() => onEvents?.click?.({ data: { destinationId: 'dubai' } })}
      >
        Select Dubai bubble
      </button>
      <span data-testid="map-option">{JSON.stringify(option.geo)}</span>
    </div>
  ),
}));
function openMap() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <ThemeProvider>
        <DestinationMap />
      </ThemeProvider>
    </QueryClientProvider>,
  );
}
describe('destination map', () => {
  it('shows an empty state when there are no demand observations', async () => {
    server.use(
      http.get('*/api/v1/forecasts/heatmap', () =>
        HttpResponse.json({ ...heatmap, cells: [] }),
      ),
    );
    openMap();
    await screen.findByRole('heading', { name: 'No destination demand' });
    expect(
      screen.queryByRole('status', { name: 'Loading destination map' }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('img', { name: 'Destination demand map' }),
    ).not.toBeInTheDocument();
  });
  it('summarizes heatmap totals, navigates from a bubble and resets the viewport', async () => {
    openMap();
    await screen.findByRole('img', { name: 'Destination demand map' });
    const dubai = destinationBubbles(heatmap).find(
      (b) => b.destinationId === 'dubai',
    )!;
    expect(
      screen.getByRole('list', { name: 'Destination demand summary' }),
    ).toHaveTextContent(`Dubai: ${formatNumber(dubai.total)} horizon units`);
    expect(screen.getByRole('link', { name: /Dubai:/ })).toHaveAttribute(
      'href',
      '/app/demand?destination=dubai',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Select Dubai bubble' }),
    );
    expect(router.navigate).toHaveBeenCalledWith({
      href: '/app/demand?destination=dubai',
    });
    await userEvent.click(screen.getByRole('button', { name: 'Fit all' }));
    expect(screen.getByTestId('map-option')).toHaveTextContent('"boundingCoords"');
  });
  it('retries map data errors', async () => {
    server.use(
      http.get(
        '*/api/v1/forecasts/heatmap',
        () => problem(503, 'Unavailable', 'Map retry.'),
        { once: true },
      ),
    );
    openMap();
    expect(await screen.findByRole('alert')).toHaveTextContent('Map retry.');
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry destination map' }),
    );
    await screen.findByRole('img', { name: 'Destination demand map' });
  });
});
