import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { describe, expect, expectTypeOf, it } from 'vitest';
import { api, ApiError, client } from './client';
import {
  queryKeys,
  useCreatePlan,
  useDestinations,
  useMeta,
  usePlan,
  useProducts,
} from './hooks';
import type { MetaResponse, PlanResponse } from './types';
import { http } from 'msw';
import { server } from '@/mocks/node';
import { problem } from '@/mocks/handlers';
import { meta } from '@/mocks/fixtures';

function setup() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={cache}>{children}</QueryClientProvider>;
  }
  return { cache, wrapper: Wrapper };
}
describe('typed API hooks', () => {
  it('returns metadata through MSW with generated types', async () => {
    const { result } = renderHook(() => useMeta(), setup());
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expectTypeOf(result.current.data).toEqualTypeOf<MetaResponse | undefined>();
    expect(result.current.data).toEqual(meta);
  });
  it('creates a plan, caches it by ID and retrieves it through usePlan', async () => {
    const context = setup();
    const { result } = renderHook(() => useCreatePlan(), context);
    let plan: PlanResponse | undefined;
    await act(async () => {
      plan = await result.current.mutateAsync({ budget: 25_000_000 });
    });
    expectTypeOf(result.current.data).toEqualTypeOf<PlanResponse | undefined>();
    expect(plan!.metrics.budget).toBe(25_000_000);
    expect(context.cache.getQueryData(queryKeys.plan(plan!.plan_id))).toEqual(
      plan,
    );
    expect(await api.plan(plan!.plan_id)).toEqual(plan);
    const fetched = renderHook(() => usePlan(plan!.plan_id), context);
    await waitFor(() => expect(fetched.result.current.isSuccess).toBe(true));
    expect(fetched.result.current.data).toEqual(plan);
  });
  it('surfaces RFC 9457 server errors as ApiError', async () => {
    server.use(
      http.post('*/api/v1/plans', () =>
        problem(501, 'Optimization unavailable', 'Retry fast mode later.'),
      ),
    );
    const { result } = renderHook(() => useCreatePlan(), setup());
    let caught: unknown;
    await act(async () => {
      try {
        await result.current.mutateAsync({ budget: 50_000_000, mode: 'fast' });
      } catch (error) {
        caught = error;
      }
    });
    expect(caught).toBeInstanceOf(ApiError);
    expect(caught).toMatchObject({
      status: 501,
      title: 'Optimization unavailable',
    });
    expect((caught as ApiError).detail).toContain('fast mode');
  });
  it('serves destinations, filtered paginated products and health', async () => {
    const context = setup();
    const destinations = renderHook(() => useDestinations(), context);
    const products = renderHook(
      () =>
        useProducts({ destination_id: 'goa', kind: 'hotel_room', limit: 1 }),
      context,
    );
    await waitFor(() =>
      expect(
        destinations.result.current.isSuccess &&
          products.result.current.isSuccess,
      ).toBe(true),
    );
    expect(destinations.result.current.data?.items).toHaveLength(12);
    expect(products.result.current.data).toMatchObject({
      total: 1,
      limit: 1,
      offset: 0,
      items: [{ destination_id: 'goa', kind: 'hotel_room' }],
    });
    expect((await client.GET('/health')).data?.status).toBe('ok');
  });
  it('returns 404 and 422 problem responses including the correct media type', async () => {
    await expect(api.plan('missing')).rejects.toMatchObject({
      status: 404,
      title: 'Plan not found',
    });
    await expect(api.products({ limit: 501 })).rejects.toMatchObject({
      status: 422,
      title: 'Invalid query parameters',
    });
    await expect(api.createPlan({ budget: -1 })).rejects.toBeInstanceOf(
      ApiError,
    );
    await expect(
      api.createPlan({ budget: 100, max_destination_share: 0 }),
    ).rejects.toMatchObject({ status: 422 });
    const result = await client.GET('/plans/{plan_id}', {
      params: { path: { plan_id: 'unknown' } },
    });
    expect(result.response.headers.get('content-type')).toContain(
      'application/problem+json',
    );
  });
  it('keeps usePlan disabled without an active ID', () => {
    const { result } = renderHook(() => usePlan(undefined), setup());
    expect(result.current.fetchStatus).toBe('idle');
  });
});
