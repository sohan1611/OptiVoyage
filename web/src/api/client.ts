import createClient from 'openapi-fetch';
import type { paths } from './schema';
import { toPlanRequest } from './requests';
import type {
  OpportunitiesParams,
  PlanInput,
  Problem,
  ProductsParams,
} from './types';

export class ApiError extends Error {
  readonly status: number;
  readonly title: string;
  readonly detail: string | undefined;
  constructor(status: number, problem?: Partial<Problem>) {
    super(problem?.detail ?? problem?.title ?? `Request failed (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.title = problem?.title ?? 'Request failed';
    this.detail = problem?.detail;
  }
}

export const client = createClient<paths>({
  baseUrl: '/api/v1',
  // Resolve relative requests in Node/jsdom as well as the browser.
  fetch: (request) => globalThis.fetch(request),
  Request: class extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(
        typeof input === 'string' && input.startsWith('/')
          ? new URL(input, globalThis.location?.origin ?? 'http://localhost')
              .href
          : input,
        init,
      );
    }
  },
});

function unwrap<T>(result: {
  data?: T;
  error?: Problem;
  response: Response;
}): T {
  if (!result.response.ok)
    throw new ApiError(result.response.status, result.error);
  if (result.data === undefined)
    throw new ApiError(result.response.status, { title: 'Empty API response' });
  return result.data;
}

export const api = {
  demandHeatmap: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/forecasts/heatmap', { signal })),
  itemForecast: async (
    productId: string,
    driverWeek?: string,
    signal?: AbortSignal,
  ) =>
    unwrap(
      await client.GET('/forecasts/items/{product_id}', {
        params: {
          path: { product_id: productId },
          query: { driver_week: driverWeek },
        },
        signal,
      }),
    ),
  opportunities: async (
    params: OpportunitiesParams = {},
    signal?: AbortSignal,
  ) =>
    unwrap(
      await client.GET('/opportunities', { params: { query: params }, signal }),
    ),
  modelMetrics: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/models/metrics', { signal })),
  meta: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/meta', { signal })),
  destinations: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/catalog/destinations', { signal })),
  products: async (params: ProductsParams = {}, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/catalog/products', {
        params: { query: params },
        signal,
      }),
    ),
  createPlan: async (body: PlanInput) =>
    unwrap(await client.POST('/plans', { body: toPlanRequest(body) })),
  plan: async (planId: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/plans/{plan_id}', {
        params: { path: { plan_id: planId } },
        signal,
      }),
    ),
};
