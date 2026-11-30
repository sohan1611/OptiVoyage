import { mockDenied, mockMe } from './identity';
import { http, HttpResponse } from 'msw';
import { z } from 'zod';
import type {
  BacktestRequest,
  Problem,
  SimActionResult,
  SimSession,
} from '@/api/types';
import { plans, createMockTask } from './optimizer-fixtures';
import {
  defaultBacktestRequest,
  strategies,
  seasons,
  reports,
  latestReport,
  storeReport,
  sessions,
  createSimulation,
  advanceSimulation,
  applyAction,
  mockPickup,
  mockLedger,
} from './operations-fixtures';

const monday = z.iso
  .date()
  .refine((date) => new Date(date + 'T00:00:00Z').getUTCDay() === 1);
const backtestRequest = z.object({
  budget: z.number().positive().max(10_000_000_000),
  seed: z.number().int().nonnegative(),
  strategies: z
    .array(
      z.enum([
        'naive_last_year',
        'proportional',
        'newsvendor_greedy',
        'optivoyage',
        'oracle',
      ]),
    )
    .min(1)
    .refine((values) => new Set(values).size === values.length)
    .default(strategies),
  seasons: z
    .array(
      z.enum([
        'diwali_2024',
        'christmas_2024',
        'summer_2025',
        'diwali_2025',
        'christmas_2025',
        'summer_2026',
      ]),
    )
    .min(1)
    .refine((values) => new Set(values).size === values.length)
    .default(seasons),
  risk_aversion: z.number().nonnegative().default(0.5),
  decision_lead_weeks: z
    .number()
    .int()
    .positive()
    .default(defaultBacktestRequest.decision_lead_weeks),
});
function failure(status: number, detail: string) {
  return HttpResponse.json<Problem>(
    {
      type: 'about:blank',
      status,
      title:
        status === 404
          ? 'Not found'
          : status === 409
            ? 'Conflict'
            : 'Invalid request',
      detail,
    },
    { status, headers: { 'Content-Type': 'application/problem+json' } },
  );
}
async function json(request: Request): Promise<unknown> {
  try {
    return await request.json();
  } catch {
    return null;
  }
}
export function createOperationsHandlers(pause: () => Promise<void>) {
  return [
    http.get('*/api/v1/backtests/latest', async () => {
      await pause();
      return latestReport
        ? HttpResponse.json(latestReport)
        : failure(404, 'Run a backtest to create the first report.');
    }),
    http.post('*/api/v1/backtests', async ({ request }) => {
      await pause();
      const denied = mockDenied(
        mockMe(request),
        'plan:write',
        'create plans or run analyses',
      );
      if (denied) return denied;
      const parsed = backtestRequest.safeParse(await json(request));
      if (!parsed.success) return failure(422, parsed.error.message);
      const input: BacktestRequest = parsed.data;
      const accepted = createMockTask('backtest', () => {
        storeReport(accepted.job_id, input);
        return accepted.job_id;
      });
      return HttpResponse.json(accepted, { status: 202 });
    }),
    http.get('*/api/v1/backtests/:backtest_id', async ({ params }) => {
      await pause();
      const report = reports.get(String(params.backtest_id));
      return report
        ? HttpResponse.json(report)
        : failure(404, 'Run a new backtest.');
    }),
    http.post('*/api/v1/sim/sessions', async ({ request }) => {
      await pause();
      const denied = mockDenied(
        mockMe(request),
        'ops:write',
        'operate live inventory sessions',
      );
      if (denied) return denied;
      const parsed = z
        .object({
          plan_id: z.string().min(1),
          seed: z.number().int().nonnegative(),
          start_week: monday.nullable().default(null),
        })
        .safeParse(await json(request));
      if (!parsed.success) return failure(422, parsed.error.message);
      const plan = plans.get(parsed.data.plan_id);
      return plan
        ? HttpResponse.json(
            createSimulation(
              plan,
              parsed.data.start_week ?? undefined,
              parsed.data.seed,
            ),
            { status: 201 },
          )
        : failure(404, 'Choose a plan from the current session.');
    }),
    http.get('*/api/v1/sim/sessions/:session_id', async ({ params }) => {
      await pause();
      const state = sessions.get(String(params.session_id));
      return state
        ? HttpResponse.json(state.session)
        : failure(404, 'Start a new simulation session.');
    }),
    http.post(
      '*/api/v1/sim/sessions/:session_id/advance',
      async ({ params, request }) => {
        await pause();
        const denied = mockDenied(
          mockMe(request),
          'ops:write',
          'operate live inventory sessions',
        );
        if (denied) return denied;
        const state = sessions.get(String(params.session_id));
        if (!state) return failure(404, 'Start a new simulation session.');
        const key = request.headers.get('Idempotency-Key');
        if (key && state.receipts.has(key))
          return HttpResponse.json(state.receipts.get(key) as SimSession);
        if (state.session.status === 'finished')
          return failure(409, 'Simulation session already finished');
        const parsed = z
          .object({
            weeks: z.number().int().min(1).max(8).default(1),
            expected_version: z.number().int().min(0).nullable().default(null),
          })
          .safeParse(await json(request));
        if (!parsed.success) return failure(422, parsed.error.message);
        if (
          parsed.data.expected_version !== null &&
          parsed.data.expected_version !== state.session.version
        )
          return failure(409, 'The session has moved on; reload it.');
        const advanced = structuredClone(
          advanceSimulation(state, parsed.data.weeks),
        );
        if (key) state.receipts.set(key, advanced);
        return HttpResponse.json(advanced);
      },
    ),
    http.get(
      '*/api/v1/sim/sessions/:session_id/pickup',
      async ({ params, request }) => {
        await pause();
        const state = sessions.get(String(params.session_id));
        if (!state) return failure(404, 'Start a new simulation session.');
        const parsed = z
          .object({ product_id: z.string().min(1), travel_week: monday })
          .safeParse(Object.fromEntries(new URL(request.url).searchParams));
        if (!parsed.success) return failure(422, parsed.error.message);
        const series = mockPickup(
          state,
          parsed.data.product_id,
          parsed.data.travel_week,
        );
        return series
          ? HttpResponse.json(series)
          : failure(404, 'Choose an item from this plan.');
      },
    ),
    http.get('*/api/v1/sim/sessions/:session_id/ledger', async ({ params }) => {
      await pause();
      const state = sessions.get(String(params.session_id));
      return state
        ? HttpResponse.json(mockLedger(state))
        : failure(404, 'Start a new simulation session.');
    }),
    http.get('*/api/v1/sim/sessions/:session_id/alerts', async ({ params }) => {
      await pause();
      const state = sessions.get(String(params.session_id));
      return state
        ? HttpResponse.json(state.alerts)
        : failure(404, 'Start a new simulation session.');
    }),
    http.get(
      '*/api/v1/sim/sessions/:session_id/timeline',
      async ({ params }) => {
        await pause();
        const state = sessions.get(String(params.session_id));
        return state
          ? HttpResponse.json(state.events)
          : failure(404, 'Start a new simulation session.');
      },
    ),
    http.post(
      '*/api/v1/sim/sessions/:session_id/actions',
      async ({ params, request }) => {
        await pause();
        const denied = mockDenied(
          mockMe(request),
          'ops:write',
          'operate live inventory sessions',
        );
        if (denied) return denied;
        const state = sessions.get(String(params.session_id));
        if (!state) return failure(404, 'Start a new simulation session.');
        const parsed = z
          .object({
            alert_id: z.string().min(1),
            action: z.enum(['reprice', 'release', 'resell', 'top_up', 'hold']),
            parameters: z
              .record(z.string(), z.unknown())
              .nullable()
              .default(null),
            expected_version: z.number().int().min(0).nullable().default(null),
            dry_run: z.boolean().default(false),
            allow_budget_overrun: z.boolean().default(false),
          })
          .safeParse(await json(request));
        if (!parsed.success) return failure(422, parsed.error.message);
        const key = request.headers.get('Idempotency-Key');
        if (key && state.receipts.has(key))
          return HttpResponse.json(state.receipts.get(key) as SimActionResult);
        if (
          parsed.data.expected_version !== null &&
          parsed.data.expected_version !== state.session.version
        )
          return failure(409, 'The session has moved on; reload it.');
        const alert = state.alerts.find(
          (item) => item.alert_id === parsed.data.alert_id,
        );
        if (!alert) return failure(404, 'Choose an alert from this session.');
        if (
          alert.status !== 'open' ||
          alert.week !== state.session.current_week
        )
          return failure(409, 'Alert already resolved or from a previous week');
        const parameters = parsed.data.parameters ?? {};
        const allowed: Record<typeof parsed.data.action, string[]> = {
          reprice: ['price_multiplier'],
          release: ['units'],
          resell: ['units', 'discount'],
          top_up: ['units'],
          hold: [],
        };
        if (
          Object.keys(parameters).some(
            (key) => !allowed[parsed.data.action].includes(key),
          )
        )
          return failure(422, 'Unsupported action parameter');
        const multiplier = parameters.price_multiplier;
        if (
          multiplier !== undefined &&
          (typeof multiplier !== 'number' ||
            !Number.isFinite(multiplier) ||
            multiplier < 0.5 ||
            multiplier > 1.5)
        )
          return failure(422, 'price_multiplier must be between 0.5 and 1.5');
        if (
          parameters.units !== undefined &&
          (typeof parameters.units !== 'number' ||
            !Number.isInteger(parameters.units) ||
            parameters.units <= 0)
        )
          return failure(422, 'units must be a positive integer');
        if (
          parameters.discount !== undefined &&
          (typeof parameters.discount !== 'number' ||
            !Number.isFinite(parameters.discount) ||
            parameters.discount < 0 ||
            parameters.discount > 1)
        )
          return failure(422, 'discount must be between 0 and 1');
        const result = applyAction(state, parsed.data);
        if (!result)
          return failure(422, 'Action could not be applied to this alert.');
        const response = structuredClone(result);
        if (key && !result.dry_run) state.receipts.set(key, response);
        return HttpResponse.json(response);
      },
    ),
  ];
}
