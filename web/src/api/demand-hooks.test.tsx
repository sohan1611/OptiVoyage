import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';
import {
  useDemandHeatmap,
  useItemForecast,
  useModelMetrics,
  useOpportunities,
} from './hooks';
import { api } from './client';
import { heatmap, modelMetrics } from '@/mocks/demand-fixtures';

function setup() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={cache}>{children}</QueryClientProvider>
    ),
  };
}
describe('demand API', () => {
  it('loads the heatmap and model metrics through typed hooks', async () => {
    const context = setup();
    const grid = renderHook(() => useDemandHeatmap(), context);
    const metrics = renderHook(() => useModelMetrics(), context);
    await waitFor(() =>
      expect(
        grid.result.current.isSuccess && metrics.result.current.isSuccess,
      ).toBe(true),
    );
    expect(grid.result.current.data).toEqual(heatmap);
    expect(metrics.result.current.data).toEqual(modelMetrics);
  });
  it('keys item drivers by product and week and does not request an absent product', async () => {
    const context = setup();
    const item = renderHook(
      ({ week }) => useItemForecast('goa-hotel_room', week),
      { ...context, initialProps: { week: '2026-11-30' } },
    );
    await waitFor(() =>
      expect(item.result.current.data?.driver_week).toBe('2026-11-30'),
    );
    const first = item.result.current.data!.drivers;
    item.rerender({ week: '2026-12-21' });
    await waitFor(() =>
      expect(item.result.current.data?.driver_week).toBe('2026-12-21'),
    );
    expect(item.result.current.data!.drivers).not.toEqual(first);
    const idle = renderHook(() => useItemForecast(undefined), context);
    expect(idle.result.current.fetchStatus).toBe('idle');
    await expect(api.itemForecast('missing')).rejects.toMatchObject({
      status: 404,
      title: 'Product not found',
    });
    await expect(
      api.itemForecast('goa-hotel_room', '2030-01-01'),
    ).rejects.toMatchObject({ status: 422 });
  });
  it('filters and paginates sixty opportunities', async () => {
    const query = renderHook(
      () =>
        useOpportunities({
          destination_id: 'goa',
          kind: 'hotel_room',
          limit: 1,
          offset: 1,
        }),
      setup(),
    );
    await waitFor(() => expect(query.result.current.isSuccess).toBe(true));
    expect(query.result.current.data).toMatchObject({
      total: 3,
      limit: 1,
      offset: 1,
      items: [{ destination_id: 'goa', kind: 'hotel_room' }],
    });
    expect((await api.opportunities()).total).toBe(60);
    await expect(api.opportunities({ limit: 501 })).rejects.toMatchObject({
      status: 422,
    });
  });
});
