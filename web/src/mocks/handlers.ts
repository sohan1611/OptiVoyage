import {
  heatmap,
  mockItemForecast,
  opportunities,
  modelMetrics,
} from './demand-fixtures';
import { delay, http, HttpResponse } from 'msw';
import { z } from 'zod';
import type { components } from '@/api/schema';
import { toPlanRequest } from '@/api/requests';
import type { PlanResponse, Problem } from '@/api/types';
import { destinations, meta, mockPlan, products } from './fixtures';

const weeksInclude = (week: string) => heatmap.weeks.includes(week);
const plans = new Map<string, PlanResponse>();
export function resetPlans() {
  plans.clear();
}
const date = z.iso
  .date()
  .refine(
    (value) => new Date(`${value}T00:00:00Z`).getUTCDay() === 1,
    'Travel weeks must be Mondays',
  );
const requestSchema = z
  .object({
    budget: z.number().finite().positive().max(10_000_000_000),
    mode: z.enum(['fast', 'exact']).optional(),
    risk_aversion: z.number().finite().min(0).optional(),
    alpha: z.number().min(0.5).max(0.995).optional(),
    max_destination_share: z.number().positive().max(1).optional(),
    max_supplier_share: z.number().positive().max(1).optional(),
    destination_ids: z.array(z.string()).nullable().optional(),
    kinds: z
      .array(z.enum(['hotel_room', 'flight_block']))
      .nullable()
      .optional(),
    horizon_start: date.nullable().optional(),
    horizon_end: date.nullable().optional(),
  })
  .refine(
    (value) =>
      (value.horizon_start ?? meta.dataset.horizon_start) <=
      (value.horizon_end ?? meta.dataset.horizon_end),
    'Horizon start must be on or before horizon end',
  );
const querySchema = z.object({
  destination_id: z.string().optional(),
  kind: z.enum(['hotel_room', 'flight_block']).optional(),
  limit: z.coerce.number().int().min(1).max(500).default(100),
  offset: z.coerce.number().int().min(0).default(0),
});
export function problem(
  status: number,
  title: string,
  detail: string,
  instance?: string,
) {
  return HttpResponse.json<Problem>(
    { type: 'about:blank', title, status, detail, instance },
    { status, headers: { 'Content-Type': 'application/problem+json' } },
  );
}
export function createHandlers(browserLatency = false) {
  const pause = async () => {
    if (browserLatency) await delay(200);
  };
  return [
    http.get('*/api/v1/forecasts/heatmap', async () => {
      await pause();
      return HttpResponse.json(heatmap);
    }),
    http.get(
      '*/api/v1/forecasts/items/:product_id',
      async ({ params, request }) => {
        await pause();
        const driverWeek =
          new URL(request.url).searchParams.get('driver_week') ?? undefined;
        if (driverWeek && !weeksInclude(driverWeek))
          return problem(
            422,
            'Invalid driver week',
            'Choose a travel week in the forecast horizon.',
            request.url,
          );
        const forecast = mockItemForecast(
          String(params.product_id),
          driverWeek,
        );
        return forecast
          ? HttpResponse.json(forecast)
          : problem(
              404,
              'Product not found',
              'Choose a product from the catalog.',
              request.url,
            );
      },
    ),
    http.get('*/api/v1/opportunities', async ({ request }) => {
      await pause();
      const parsed = querySchema.safeParse(
        Object.fromEntries(new URL(request.url).searchParams),
      );
      if (!parsed.success)
        return problem(
          422,
          'Invalid query parameters',
          parsed.error.message,
          request.url,
        );
      const { destination_id, kind, limit, offset } = parsed.data;
      const items = opportunities.filter(
        (item) =>
          (!destination_id || item.destination_id === destination_id) &&
          (!kind || item.kind === kind),
      );
      return HttpResponse.json({
        items: items.slice(offset, offset + limit),
        total: items.length,
        limit,
        offset,
      });
    }),
    http.get('*/api/v1/models/metrics', async () => {
      await pause();
      return HttpResponse.json(modelMetrics);
    }),
    http.get('*/api/v1/health', async () => {
      await pause();
      return HttpResponse.json<components['schemas']['HealthResponse']>({
        status: 'ok',
        version: '0.1.0',
        engine_version: meta.engine_version,
        environment: 'mock',
      });
    }),
    http.get('*/api/v1/meta', async () => {
      await pause();
      return HttpResponse.json(meta);
    }),
    http.get('*/api/v1/catalog/destinations', async () => {
      await pause();
      return HttpResponse.json<components['schemas']['DestinationList']>({
        items: destinations,
      });
    }),
    http.get<
      Record<string, string>,
      never,
      components['schemas']['ProductPage'] | Problem
    >('*/api/v1/catalog/products', async ({ request }) => {
      await pause();
      const result = querySchema.safeParse(
        Object.fromEntries(new URL(request.url).searchParams),
      );
      if (!result.success)
        return problem(
          422,
          'Invalid query parameters',
          result.error.issues.map((issue) => issue.message).join('; '),
          request.url,
        );
      const { destination_id, kind, limit, offset } = result.data;
      const filtered = products.filter(
        (product) =>
          (!destination_id || product.destination_id === destination_id) &&
          (!kind || product.kind === kind),
      );
      return HttpResponse.json<components['schemas']['ProductPage']>({
        items: filtered.slice(offset, offset + limit),
        total: filtered.length,
        limit,
        offset,
      });
    }),
    http.post<Record<string, string>, never, PlanResponse | Problem>(
      '*/api/v1/plans',
      async ({ request }) => {
        await pause();
        let body: unknown;
        try {
          body = await request.json();
        } catch {
          return problem(
            422,
            'Invalid request',
            'The request body must be valid JSON.',
            request.url,
          );
        }
        const result = requestSchema.safeParse(body);
        if (!result.success)
          return problem(
            422,
            'Invalid request',
            result.error.issues.map((issue) => issue.message).join('; '),
            request.url,
          );
        const input = toPlanRequest(result.data);
        if (input.mode === 'exact')
          return problem(
            501,
            'Exact mode arrives in M3',
            'Use fast mode to build a plan with the current engine.',
            request.url,
          );
        const plan = mockPlan(input);
        plans.set(plan.plan_id, plan);
        return HttpResponse.json(plan, { status: 201 });
      },
    ),
    http.get<{ plan_id: string }, never, PlanResponse | Problem>(
      '*/api/v1/plans/:plan_id',
      async ({ params, request }) => {
        await pause();
        const plan = plans.get(String(params.plan_id));
        return plan
          ? HttpResponse.json(plan)
          : problem(
              404,
              'Plan not found',
              'Create a new plan; this plan ID is not in the current session.',
              request.url,
            );
      },
    ),
  ];
}
export const handlers = createHandlers();
