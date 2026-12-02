import createClient from 'openapi-fetch';
import { requestWithRecovery } from './request-transport';
import { API_BASE_URL } from './base-url';
import type { paths } from './schema';
import { toFrontierRequest, toPlanRequest } from './requests';
import type {
  OpportunitiesParams,
  PlanInput,
  Problem,
  ProductsParams,
  FrontierInput,
  RiskRequest,
  BacktestInput,
  AssistantRequest,
  SimSessionRequest,
  SimActionInput,
  JobAccepted,
  SubmittedJob,
  SupplierParams,
  ImportPlan,
  OrdersParams,
  OrderAction,
  OrderTransition,
  CalendarParams,
  PlanReportFormat,
  Credentials,
  PasswordChange,
  Role,
} from './types';

export class ApiError extends Error {
  readonly status: number;
  readonly title: string;
  readonly detail: string | undefined;
  readonly issues: readonly unknown[];
  readonly retryAfter: string | null;
  constructor(
    status: number,
    problem?: Partial<Problem>,
    retryAfter: string | null = null,
  ) {
    super(problem?.detail ?? problem?.title ?? `Request failed (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.retryAfter = retryAfter;
    this.title = problem?.title ?? 'Request failed';
    this.detail = problem?.detail;
    this.issues = Array.isArray(problem?.errors) ? problem.errors : [];
  }
}

// Defaulted request fields may be omitted while generated report shapes stay intact.
type ApiPaths = Omit<paths, '/backtests'> & {
  '/backtests': Omit<paths['/backtests'], 'post'> & {
    post: Omit<paths['/backtests']['post'], 'requestBody'> & {
      requestBody: { content: { 'application/json': BacktestInput } };
    };
  };
};

export const client = createClient<ApiPaths>({
  baseUrl: API_BASE_URL,
  // Resolve relative requests in Node/jsdom as well as the browser.
  fetch: requestWithRecovery,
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

function assertOk(result: { error?: Problem; response: Response }) {
  if (!result.response.ok)
    throw new ApiError(
      result.response.status,
      result.error,
      result.response.headers.get('retry-after'),
    );
}

function unwrap<T>(result: {
  data?: T;
  error?: Problem;
  response: Response;
}): T {
  assertOk(result);
  if (result.data === undefined)
    throw new ApiError(result.response.status, { title: 'Empty API response' });
  return result.data;
}

const idempotency = (key?: string) =>
  key ? { 'Idempotency-Key': key } : undefined;

/** Marks a 200 job acknowledgement as attached to an equivalent job that was already accepted. */
function submitted(accepted: JobAccepted, response: Response): SubmittedJob {
  return { ...accepted, attached: response.status === 200 };
}

async function createPlan(body: PlanInput, signal?: AbortSignal, key?: string) {
  const result = await client.POST('/plans', {
    body: toPlanRequest(body),
    params: { header: idempotency(key) },
    signal,
  });
  const data = unwrap(result);
  return 'job_id' in data ? submitted(data, result.response) : data;
}

/** Sends uploads as multipart form data; the typed body only satisfies the contract shape. */
function uploadForm(
  files: readonly File[],
  fields: Record<string, string> = {},
) {
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) form.append(key, value);
  for (const file of files) form.append('files', file, file.name);
  return () => form;
}

export const api = {
  registerAccount: async (body: Credentials, signal?: AbortSignal) =>
    unwrap(await client.POST('/auth/register', { body, signal })),
  loginAccount: async (body: Credentials, signal?: AbortSignal) =>
    unwrap(await client.POST('/auth/login', { body, signal })),
  loginGoogle: async (credential: string, signal?: AbortSignal) =>
    unwrap(await client.POST('/auth/google', { body: { credential }, signal })),
  logoutAccount: async () => assertOk(await client.POST('/auth/logout')),
  changeAccountPassword: async (body: PasswordChange, signal?: AbortSignal) =>
    assertOk(await client.POST('/auth/password', { body, signal })),
  listUsers: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/admin/users', { signal })),
  updateUserRole: async (id: string, role: Role) =>
    unwrap(
      await client.PATCH('/admin/users/{id}', {
        params: { path: { id } },
        body: { role, tenant: null, new_password: null },
      }),
    ),
  calendar: async (params: CalendarParams, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/calendar', { params: { query: params }, signal }),
    ),
  financials: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/plans/{plan_id}/financials', {
        params: { path: { plan_id: id } },
        signal,
      }),
    ),
  planReport: async (id: string, format: PlanReportFormat) => {
    const result = await client.GET(`/plans/{plan_id}/report.${format}`, {
      params: { path: { plan_id: id } },
      parseAs: 'blob',
    });
    return {
      blob: unwrap(result),
      disposition: result.response.headers.get('content-disposition'),
    };
  },
  me: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/me', { signal })),
  orders: async (params: OrdersParams, signal?: AbortSignal) =>
    unwrap(await client.GET('/orders', { params: { query: params }, signal })),
  draftOrders: async (planId: string, key: string) =>
    unwrap(
      await client.POST('/orders', {
        body: { plan_id: planId },
        params: { header: idempotency(key) },
      }),
    ),
  order: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/orders/{order_id}', {
        params: { path: { order_id: id } },
        signal,
      }),
    ),
  transitionOrder: async (
    id: string,
    action: OrderAction,
    body: OrderTransition,
  ) =>
    unwrap(
      await client.POST(`/orders/{order_id}/${action}`, {
        params: { path: { order_id: id } },
        body,
      }),
    ),
  orderAudit: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/audit', {
        params: { query: { entity: 'order', entity_id: id, limit: 100 } },
        signal,
      }),
    ),
  importSchema: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/imports/schema', { signal })),
  importedDatasets: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/imports/datasets', { signal })),
  previewImport: async (files: readonly File[]) =>
    unwrap(
      await client.POST('/imports/preview', {
        body: { files: [] },
        bodySerializer: uploadForm(files),
      }),
    ),
  validateImport: async (plan: ImportPlan, files: readonly File[]) => {
    const fields = { plan: JSON.stringify(plan) };
    return unwrap(
      await client.POST('/imports/validate', {
        body: { ...fields, files: [] },
        bodySerializer: uploadForm(files, fields),
      }),
    );
  },
  publishImport: async (
    plan: ImportPlan,
    name: string,
    files: readonly File[],
  ) => {
    const fields = { plan: JSON.stringify(plan), name };
    return unwrap(
      await client.POST('/imports', {
        body: { ...fields, files: [] },
        bodySerializer: uploadForm(files, fields),
      }),
    );
  },
  assistantChat: async (body: AssistantRequest, signal?: AbortSignal) =>
    unwrap(await client.POST('/assistant/chat', { body, signal })),
  health: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/health', { signal })),
  createBacktest: async (body: BacktestInput, key?: string) => {
    const result = await client.POST('/backtests', {
      body,
      params: { header: idempotency(key) },
    });
    return submitted(unwrap(result), result.response);
  },
  latestBacktest: async (signal?: AbortSignal) => {
    const result = await client.GET('/backtests/latest', { signal });
    if (result.response.status === 404) return null;
    return unwrap(result);
  },
  backtest: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/backtests/{backtest_id}', {
        params: { path: { backtest_id: id } },
        signal,
      }),
    ),
  createSimSession: async (body: SimSessionRequest) =>
    unwrap(await client.POST('/sim/sessions', { body })),
  simSession: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/sim/sessions/{session_id}', {
        params: { path: { session_id: id } },
        signal,
      }),
    ),
  advanceSimSession: async (
    id: string,
    weeks = 1,
    expectedVersion: number | null = null,
    key?: string,
  ) =>
    unwrap(
      await client.POST('/sim/sessions/{session_id}/advance', {
        params: { path: { session_id: id }, header: idempotency(key) },
        body: { weeks, expected_version: expectedVersion },
      }),
    ),
  simPickup: async (
    id: string,
    product: string,
    week: string,
    signal?: AbortSignal,
  ) =>
    unwrap(
      await client.GET('/sim/sessions/{session_id}/pickup', {
        params: {
          path: { session_id: id },
          query: { product_id: product, travel_week: week },
        },
        signal,
      }),
    ),
  simLedger: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/sim/sessions/{session_id}/ledger', {
        params: { path: { session_id: id } },
        signal,
      }),
    ),
  simAlerts: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/sim/sessions/{session_id}/alerts', {
        params: { path: { session_id: id } },
        signal,
      }),
    ),
  simTimeline: async (id: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/sim/sessions/{session_id}/timeline', {
        params: { path: { session_id: id } },
        signal,
      }),
    ),
  applySimAction: async (id: string, body: SimActionInput, key?: string) =>
    unwrap(
      await client.POST('/sim/sessions/{session_id}/actions', {
        params: { path: { session_id: id }, header: idempotency(key) },
        body: {
          expected_version: null,
          dry_run: false,
          allow_budget_overrun: false,
          ...body,
        },
      }),
    ),
  simulateRisk: async (body: RiskRequest) =>
    unwrap(await client.POST('/risk/simulate', { body })),
  stressTests: async (signal?: AbortSignal) =>
    unwrap(await client.GET('/risk/stress-tests', { signal })),
  pricingCurve: async (
    productId: string,
    travelWeek: string,
    signal?: AbortSignal,
  ) =>
    unwrap(
      await client.GET('/pricing/{product_id}', {
        params: {
          path: { product_id: productId },
          query: { travel_week: travelWeek },
        },
        signal,
      }),
    ),
  timingAnalysis: async (
    productId: string,
    travelWeek: string,
    signal?: AbortSignal,
  ) =>
    unwrap(
      await client.GET('/timing/{product_id}', {
        params: {
          path: { product_id: productId },
          query: { travel_week: travelWeek },
        },
        signal,
      }),
    ),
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
  suppliers: async (params: SupplierParams, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/suppliers', { params: { query: params }, signal }),
    ),
  supplier: async (id: string, planId?: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/suppliers/{supplier_id}', {
        params: { path: { supplier_id: id }, query: { plan_id: planId } },
        signal,
      }),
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
  createPlan,
  fastPlan: async (body: PlanInput, signal?: AbortSignal) => {
    const result = await createPlan({ ...body, mode: 'fast' }, signal);
    if (!('plan_id' in result))
      throw new ApiError(202, {
        title: 'Expected a fast plan',
        detail: 'The server queued an immediate estimate. Retry the request.',
      });
    return result;
  },
  exactPlan: async (body: PlanInput, key?: string) => {
    const result = await createPlan({ ...body, mode: 'exact' }, undefined, key);
    if (!('job_id' in result))
      throw new ApiError(201, {
        title: 'Expected an optimization job',
        detail: 'The server returned an immediate plan for exact mode.',
      });
    return result;
  },
  job: async (jobId: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/jobs/{job_id}', {
        params: { path: { job_id: jobId } },
        signal,
      }),
    ),
  cancelJob: async (jobId: string) => {
    const result = await client.DELETE('/jobs/{job_id}', {
      params: { path: { job_id: jobId } },
    });
    if (!result.response.ok)
      throw new ApiError(result.response.status, result.error);
  },
  createFrontier: async (body: FrontierInput, key?: string) => {
    const result = await client.POST('/plans/frontier', {
      body: toFrontierRequest(body),
      params: { header: idempotency(key) },
    });
    return submitted(unwrap(result), result.response);
  },
  frontier: async (frontierId: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/plans/frontier/{frontier_id}', {
        params: { path: { frontier_id: frontierId } },
        signal,
      }),
    ),
  plan: async (planId: string, signal?: AbortSignal) =>
    unwrap(
      await client.GET('/plans/{plan_id}', {
        params: { path: { plan_id: planId } },
        signal,
      }),
    ),
};
