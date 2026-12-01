import {
  mockCalendar,
  mockFinancials,
  mockTruncatedCalendar,
} from './procurement-fixtures';
import { createOrderHandlers, resetOrderMocks } from './order-handlers';
import { createAccountHandlers } from './account-handlers';
import { mockAccountsCapability, resetMockAccounts } from './account-fixtures';
import { mockDenied, mockMe } from './identity';
import { mockSupplier, mockSuppliers } from './supplier-fixtures';
import { assistantHandler } from './assistant-handler';
import { createOperationsHandlers } from './operations-handlers';
import { resetOperationsMocks } from './operations-fixtures';
import {
  importedDatasets,
  importSchema,
  previewFile,
  publishDataset,
  resetImportMocks,
  validateFiles,
} from './import-fixtures';
import {
  mockPricing,
  mockRisk,
  mockTiming,
  stressTests,
} from './analysis-fixtures';
import {
  heatmap,
  mockItemForecast,
  opportunities,
  modelMetrics,
} from './demand-fixtures';
import { delay, http, HttpResponse } from 'msw';
import { z } from 'zod';
import type { components } from '@/api/schema';
import { toFrontierRequest, toPlanRequest } from '@/api/requests';
import type {
  CalendarKind,
  CalendarParams,
  ImportPlan,
  JobAccepted,
  PlanResponse,
  Problem,
} from '@/api/types';
import {
  destinations,
  meta,
  mockOfferControlError,
  mockPlan,
  products,
} from './fixtures';

const weeksInclude = (week: string) => heatmap.weeks.includes(week);
import {
  plans,
  frontiers,
  createMockJob,
  getMockJob,
  cancelMockJob,
  mockJobStream,
  resetOptimizerMocks,
} from './optimizer-fixtures';
export function resetPlans() {
  resetOptimizerMocks();
  resetOperationsMocks();
  resetImportMocks();
  resetOrderMocks();
  resetMockAccounts();
}
const date = z.iso
  .date()
  .refine(
    (value) => new Date(`${value}T00:00:00Z`).getUTCDay() === 1,
    'Travel weeks must be Mondays',
  );
const offerControls = {
  include_offer_ids: z.array(z.string()).nullable().optional(),
  exclude_offer_ids: z.array(z.string()).nullable().optional(),
  locked_quantities: z
    .record(z.string(), z.number().int().nonnegative())
    .nullable()
    .optional(),
};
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
    ...offerControls,
  })
  .refine(
    (value) =>
      (value.horizon_start ?? meta.dataset.horizon_start) <=
      (value.horizon_end ?? meta.dataset.horizon_end),
    'Horizon start must be on or before horizon end',
  );
const frontierSchema = z
  .object({
    budget: z.number().finite().positive().max(10_000_000_000),
    risk_aversions: z
      .array(z.number().finite().nonnegative())
      .min(1)
      .optional(),
    budget_multipliers: z
      .array(z.number().finite().positive())
      .min(1)
      .nullable()
      .optional(),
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
    ...offerControls,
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
function validationProblem(error: z.ZodError, instance: string) {
  return HttpResponse.json(
    {
      type: 'about:blank',
      title: 'Unprocessable Entity',
      status: 422,
      detail: 'Request validation failed.',
      instance,
      errors: error.issues.map((issue) => ({
        loc: ['body', ...issue.path.map(String)],
        msg: issue.message,
      })),
    },
    { status: 422, headers: { 'Content-Type': 'application/problem+json' } },
  );
}

export function createHandlers(browserLatency = false) {
  const pause = async () => {
    if (browserLatency) await delay(200);
  };
  const uploads = async (request: Request) => {
    const form = await request.formData();
    const files = new Map<string, string>();
    for (const value of form.getAll('files'))
      if (typeof value !== 'string') files.set(value.name, await value.text());
    const plan = form.get('plan');
    const name = form.get('name');
    return {
      files,
      name: typeof name === 'string' ? name : '',
      plan: typeof plan === 'string' ? (JSON.parse(plan) as ImportPlan) : null,
    };
  };
  const report = (
    extension: 'pdf' | 'xlsx',
    contentType: string,
    body: string,
  ) =>
    http.get(
      `*/api/v1/plans/:plan_id/report.${extension}`,
      async ({ params, request }) => {
        await pause();
        const id = String(params.plan_id);
        if (!plans.has(id))
          return problem(404, 'Not Found', 'Unknown plan: ' + id, request.url);
        return new HttpResponse(new TextEncoder().encode(body), {
          headers: {
            'Content-Type': contentType,
            'Content-Disposition': `attachment; filename="optivoyage-plan-${id}-${meta.dataset.as_of}.${extension}"`,
          },
        });
      },
    );
  return [
    report('pdf', 'application/pdf', '%PDF-1.4\nDemo executive summary'),
    report(
      'xlsx',
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      'PK\u0003\u0004Demo workbook',
    ),
    http.get(
      '*/api/v1/plans/:plan_id/financials',
      async ({ params, request }) => {
        await pause();
        const id = String(params.plan_id);
        const plan = plans.get(id);
        return plan
          ? HttpResponse.json(mockFinancials(plan))
          : problem(404, 'Not Found', 'Unknown plan: ' + id, request.url);
      },
    ),
    http.get('*/api/v1/calendar', async ({ request }) => {
      await pause();
      const query = new URL(request.url).searchParams;
      const filters: CalendarParams = {
        plan_id: query.get('plan_id') ?? undefined,
        destination_id: query.get('destination_id') ?? undefined,
        supplier_id: query.get('supplier_id') ?? undefined,
        from: query.get('from') ?? undefined,
        to: query.get('to') ?? undefined,
        kinds: query.getAll('kinds') as CalendarKind[],
      };
      const plan = filters.plan_id ? plans.get(filters.plan_id) : undefined;
      if (filters.plan_id && !plan)
        return problem(
          404,
          'Not Found',
          'Unknown plan: ' + filters.plan_id,
          request.url,
        );
      if (filters.from && filters.to && filters.from > filters.to)
        return problem(
          422,
          'Invalid calendar window',
          'From week must be on or before To week.',
          request.url,
        );
      return HttpResponse.json(
        [...query].length
          ? mockCalendar(filters, plan)
          : mockTruncatedCalendar(filters),
      );
    }),
    http.get('*/api/v1/imports/schema', async () => {
      await pause();
      return HttpResponse.json(importSchema);
    }),
    http.get('*/api/v1/imports/datasets', async () => {
      await pause();
      return HttpResponse.json({
        active_dataset: 'small',
        items: importedDatasets,
      });
    }),
    http.post('*/api/v1/imports/preview', async ({ request }) => {
      await pause();
      const { files } = await uploads(request);
      if ([...files.keys()].some((name) => !/\.(csv|parquet)$/i.test(name)))
        return problem(
          415,
          'Unsupported file type',
          'Upload CSV or Parquet files.',
          request.url,
        );
      return HttpResponse.json({
        files: [...files].map(([name, text]) => previewFile(name, text)),
      });
    }),
    http.post('*/api/v1/imports/validate', async ({ request }) => {
      await pause();
      const { files, plan } = await uploads(request);
      if (!plan)
        return problem(
          422,
          'Invalid import plan',
          'plan: Field required',
          request.url,
        );
      return HttpResponse.json(validateFiles(plan, files));
    }),
    http.post('*/api/v1/imports', async ({ request }) => {
      await pause();
      const denied = mockDenied(
        mockMe(request),
        'data:publish',
        'publish imported datasets',
      );
      if (denied) return denied;
      const { files, plan, name } = await uploads(request);
      if (!plan)
        return problem(
          422,
          'Invalid import plan',
          'plan: Field required',
          request.url,
        );
      if (['tiny', 'small', 'full'].includes(name))
        return problem(
          422,
          'Invalid dataset name',
          'Presets are reserved names.',
          request.url,
        );
      const validation = validateFiles(plan, files);
      if (!validation.valid)
        return problem(
          422,
          'Import is not valid',
          'Fix the errors shown by the dry run, then publish again.',
          request.url,
        );
      const dataset = publishDataset(plan, name, validation);
      const existing = importedDatasets.find((item) => item.name === name);
      if (existing && existing.content_hash !== dataset.content_hash)
        return problem(
          409,
          'Dataset exists',
          `Dataset '${name}' already contains different content; import with a new name`,
          request.url,
        );
      if (!existing) importedDatasets.unshift(dataset);
      return HttpResponse.json(existing ?? dataset, { status: 201 });
    }),
    ...createOperationsHandlers(pause),
    ...createOrderHandlers(pause),
    ...createAccountHandlers(pause),
    assistantHandler('ready', pause),
    http.get('*/api/v1/risk/stress-tests', async () => {
      await pause();
      return HttpResponse.json(stressTests);
    }),
    http.post('*/api/v1/risk/simulate', async ({ request }) => {
      await pause();
      const denied = mockDenied(
        mockMe(request),
        'plan:write',
        'create plans or run analyses',
      );
      if (denied) return denied;
      const parsed = z
        .object({
          plan_id: z.string().min(1),
          seed: z.number().int().nonnegative(),
          n_scenarios: z.number().int().min(1).max(50000).default(10000),
          stress_ids: z.array(z.string()).nullable().default(null),
        })
        .safeParse(await request.json());
      if (!parsed.success)
        return problem(
          422,
          'Invalid simulation request',
          parsed.error.message,
          request.url,
        );
      const plan = plans.get(parsed.data.plan_id);
      if (!plan)
        return problem(
          404,
          'Plan not found',
          'Choose a plan from the current session.',
          request.url,
        );
      if (
        parsed.data.stress_ids?.some(
          (id) => !stressTests.some((test) => test.stress_id === id),
        )
      )
        return problem(
          404,
          'Stress test not found',
          'Choose an available stress test.',
          request.url,
        );
      return HttpResponse.json(mockRisk(plan, parsed.data));
    }),
    ...(['pricing', 'timing'] as const).map((kind) =>
      http.get(`*/api/v1/${kind}/:product_id`, async ({ params, request }) => {
        await pause();
        const week = new URL(request.url).searchParams.get('travel_week');
        if (!date.safeParse(week).success)
          return problem(
            422,
            'Invalid travel week',
            'Choose a Monday travel week.',
            request.url,
          );
        const id = String(params.product_id);
        if (
          !products.some((product) => product.product_id === id) ||
          !weeksInclude(week!)
        )
          return problem(
            404,
            'Product or week not found',
            'Choose a product and week in the current horizon.',
            request.url,
          );
        return HttpResponse.json(
          kind === 'pricing' ? mockPricing(id, week!) : mockTiming(id, week!),
        );
      }),
    ),
    http.get('*/api/v1/suppliers', async ({ request }) => {
      await pause();
      const query = new URL(request.url).searchParams;
      const kind = query.get('kind');
      if (kind != null && kind !== 'hotel_room' && kind !== 'flight_block')
        return problem(
          422,
          'Invalid inventory kind',
          'Choose a supported inventory kind.',
          request.url,
        );
      const planId = query.get('plan_id');
      const plan = planId ? plans.get(planId) : undefined;
      if (planId && !plan)
        return problem(
          404,
          'Plan not found',
          'Choose a plan from the current session.',
          request.url,
        );
      return HttpResponse.json(
        mockSuppliers(
          { destination_id: query.get('destination_id'), kind },
          plan,
        ),
      );
    }),
    http.get('*/api/v1/suppliers/:supplier_id', async ({ request, params }) => {
      await pause();
      const planId = new URL(request.url).searchParams.get('plan_id');
      const plan = planId ? plans.get(planId) : undefined;
      if (planId && !plan)
        return problem(
          404,
          'Plan not found',
          'Choose a plan from the current session.',
          request.url,
        );
      const supplier = mockSupplier(String(params.supplier_id), plan);
      return supplier
        ? HttpResponse.json(supplier)
        : problem(
            404,
            'Supplier not found',
            'Choose a supplier from the catalog.',
            request.url,
          );
    }),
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
      const params = new URL(request.url).searchParams;
      const itemIds = params.getAll('item_ids');
      const offerIds = params.getAll('offer_ids');
      const parsed = querySchema.safeParse(Object.fromEntries(params));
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
          (!kind || item.kind === kind) &&
          (!itemIds.length || itemIds.includes(item.item_id)) &&
          (!offerIds.length ||
            (item.offer_id != null && offerIds.includes(item.offer_id))),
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
    http.get('*/api/v1/jobs/:job_id/events', ({ params, request }) => {
      const id = String(params.job_id);
      if (!getMockJob(id))
        return problem(
          404,
          'Job not found',
          'Start a new optimization.',
          request.url,
        );
      return new HttpResponse(mockJobStream(id, request.signal), {
        headers: {
          'Content-Type': 'text/event-stream',
          'Cache-Control': 'no-cache',
          Connection: 'keep-alive',
        },
      });
    }),
    http.get('*/api/v1/jobs/:job_id', ({ params, request }) => {
      const job = getMockJob(String(params.job_id));
      return job
        ? HttpResponse.json(job)
        : problem(
            404,
            'Job not found',
            'Start a new optimization.',
            request.url,
          );
    }),
    http.delete('*/api/v1/jobs/:job_id', ({ params, request }) => {
      const result = cancelMockJob(String(params.job_id));
      if (result === 'missing')
        return problem(
          404,
          'Job not found',
          'Start a new optimization.',
          request.url,
        );
      if (result === 'finished')
        return problem(
          409,
          'Job already finished',
          'This optimization can no longer be cancelled.',
          request.url,
        );
      return new HttpResponse(null, { status: 204 });
    }),
    http.post('*/api/v1/plans/frontier', async ({ request }) => {
      await pause();
      const denied = mockDenied(
        mockMe(request),
        'plan:write',
        'create plans or run analyses',
      );
      if (denied) return denied;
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
      const result = frontierSchema.safeParse(body);
      if (!result.success) return validationProblem(result.error, request.url);
      const input = toFrontierRequest(result.data);
      const error = mockOfferControlError(
        input,
        Math.min(...(input.budget_multipliers ?? [1])),
      );
      if (error)
        return problem(422, 'Invalid offer controls', error, request.url);
      return HttpResponse.json(createMockJob(input, 'frontier'), {
        status: 202,
      });
    }),
    http.get('*/api/v1/plans/frontier/:frontier_id', ({ params, request }) => {
      const frontier = frontiers.get(String(params.frontier_id));
      return frontier
        ? HttpResponse.json(frontier)
        : problem(
            404,
            'Frontier not found',
            'Compute a frontier for the current constraints.',
            request.url,
          );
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
      return HttpResponse.json({
        ...meta,
        capabilities: {
          ...meta.capabilities,
          accounts: mockAccountsCapability(),
        },
      });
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
    http.post('*/api/v1/plans', async ({ request }) => {
      await pause();
      const denied = mockDenied(
        mockMe(request),
        'plan:write',
        'create plans or run analyses',
      );
      if (denied) return denied;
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
      if (!result.success) return validationProblem(result.error, request.url);
      const input = toPlanRequest(result.data);
      const error = mockOfferControlError(input);
      if (error)
        return problem(422, 'Invalid offer controls', error, request.url);
      if (input.mode === 'exact')
        return HttpResponse.json(createMockJob(input, 'exact_plan'), {
          status: 202,
        });
      const plan = mockPlan(input);
      plans.set(plan.plan_id, plan);
      return HttpResponse.json(plan, { status: 201 });
    }),
    http.get<{ plan_id: string }, never, PlanResponse | JobAccepted | Problem>(
      '*/api/v1/plans/:plan_id',
      async ({ params, request }) => {
        await pause();
        const plan = plans.get(String(params.plan_id));
        return plan
          ? HttpResponse.json(plan)
          : problem(
              404,
              'Plan not found',
              `Unknown plan: ${params.plan_id}`,
              request.url,
            );
      },
    ),
  ];
}
export const handlers = createHandlers();
