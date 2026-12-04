import { http, HttpResponse } from 'msw';
import { z } from 'zod';
import type { AssistantResponse, Problem } from '@/api/types';
import { formatINR, formatNumber, formatPct } from '@/lib/format';
import { meta } from './fixtures';
import { opportunities, mockItemForecast } from './demand-fixtures';
import { mockTiming } from './analysis-fixtures';
import { latestReport, sessions } from './operations-fixtures';
import { plans } from './optimizer-fixtures';

const requestSchema = z.object({
  messages: z
    .array(
      z.object({
        content: z.string().max(2000),
        role: z.enum(['user', 'assistant']),
      }),
    )
    .min(1)
    .max(20)
    .refine((messages) => messages.at(-1)?.role === 'user'),
  context: z
    .object({
      plan_id: z.string().nullish(),
      page: z.string().nullish(),
      session_id: z.string().nullish(),
      product_id: z.string().nullish(),
      travel_week: z.iso.date().nullish(),
    })
    .optional(),
});

type ChatInput = z.infer<typeof requestSchema>;
type Reference = AssistantResponse['references'][number];
type Reply = Pick<AssistantResponse, 'reply' | 'tools_used' | 'references'>;

function reply(
  text: string,
  name: string,
  summary: string,
  reference: Reference,
): Reply {
  return {
    reply: text,
    tools_used: [{ name, summary }],
    references: [reference],
  };
}

function groundedReply({ messages, context }: ChatInput): Reply {
  const question = messages.at(-1)!.content.toLowerCase();
  const plan = context?.plan_id ? plans.get(context.plan_id) : undefined;
  const search = plan ? '?plan=' + encodeURIComponent(plan.plan_id) : '';
  const page = context?.page;
  if (/newsvendor|benchmark|oracle/.test(question) || page === 'proof') {
    const summary = latestReport?.summary;
    const model = summary?.find((row) => row.strategy === 'optivoyage');
    const baseline = summary?.find(
      (row) => row.strategy === 'newsvendor_greedy',
    );
    return reply(
      model && baseline
        ? `**Across the evaluated seasons**, OptiVoyage earned ${formatINR(model.total_realized_profit)} versus ${formatINR(baseline.total_realized_profit)} for newsvendor greedy. The oracle used realized demand in hindsight.`
        : 'Open Proof to run or load a seasonal backtest before comparing strategies.',
      'get_backtest',
      'Checked the latest backtest',
      {
        kind: 'backtest',
        id: 'latest',
        label: 'Backtest proof',
        path: '/app/proof',
      },
    );
  }
  if (/alert/.test(question) || page === 'live-ops') {
    const session = context?.session_id
      ? sessions.get(context.session_id)
      : undefined;
    const top = session?.alerts
      .filter(({ status }) => status === 'open')
      .sort((a, b) => (b.priority ?? -Infinity) - (a.priority ?? -Infinity))[0];
    const query = session
      ? '?' +
        new URLSearchParams({
          plan: session.session.plan_id,
          session: session.session.session_id,
        }).toString()
      : search;
    return reply(
      top
        ? `**${top.product_name}** has the highest-priority open alert. ${top.message}`
        : session
          ? 'This session has no open alerts.'
          : 'Start or select a Live Ops session to see its alert priorities.',
      'get_live_ops',
      'Checked session alerts',
      {
        kind: 'session',
        id: session?.session.session_id ?? 'live-ops',
        label: 'Live Ops alert inbox',
        path: '/app/live-ops' + query,
      },
    );
  }
  if (page === 'pricing' && context?.product_id && context.travel_week) {
    const timing = mockTiming(context.product_id, context.travel_week);
    const query = new URLSearchParams({
      product: context.product_id,
      week: context.travel_week,
    });
    if (plan) query.set('plan', plan.plan_id);
    return reply(
      `**${timing.recommendation === 'buy_now' ? 'Buy now' : 'Wait'}** is the current timing recommendation for the week of ${context.travel_week}. Check the deadline and rate comparison before committing.`,
      'get_pricing',
      'Checked the purchase timing',
      {
        kind: 'product',
        id: context.product_id,
        label: 'Pricing and timing',
        path: '/app/pricing?' + query.toString(),
      },
    );
  }
  if (page === 'demand' || page === 'model-lab') {
    const forecast = context?.product_id
      ? mockItemForecast(context.product_id, context.travel_week ?? undefined)
      : undefined;
    const point = forecast?.forecast.find(
      ({ stay_week }) => stay_week === context?.travel_week,
    );
    return reply(
      point
        ? `The median forecast is **${formatNumber(point.q50)} units** for this week. The P10–P90 range is ${formatNumber(point.q10)}–${formatNumber(point.q90)} units.`
        : 'Select a product and travel week in Demand Explorer to review its forecast range.',
      'get_forecast',
      'Checked the demand forecast',
      {
        kind: 'product',
        id: context?.product_id ?? 'demand',
        label: 'Demand Explorer',
        path: '/app/demand',
      },
    );
  }
  if (page === 'opportunities') {
    const top = opportunities[0]!;
    return reply(
      `**${top.product_name}** ranks first in the current opportunity list. Its score combines demand gap, unit margin and sell-through probability.`,
      'get_opportunities',
      'Checked ranked opportunities',
      {
        kind: 'opportunities',
        id: 'opportunities',
        label: 'Browse opportunities',
        path: '/app/opportunities',
      },
    );
  }
  if (/risk|concentrat/.test(question) || page === 'risk') {
    return reply(
      plan
        ? `The plan has **${formatINR(plan.metrics.expected_unsold_cost)}** in expected unsold inventory cost. Open Risk Lab to compare downside scenarios.`
        : 'Select a plan in Risk Lab to see the risks of its allocation.',
      'get_plan_risk',
      plan ? `Looked up plan ${plan.plan_id}` : 'Checked for a selected plan',
      {
        kind: 'plan',
        id: plan?.plan_id ?? 'risk',
        label: 'Plan risk',
        path: '/app/risk' + search,
      },
    );
  }
  const reference: Reference = {
    kind: 'plan',
    id: plan?.plan_id ?? 'command-center',
    label: 'Open purchase plan',
    path: '/app/command-center' + search,
  };
  if (!plan)
    return reply(
      'Choose a plan in Command Center to review its allocation and deadlines.',
      'get_plan',
      'Checked for a selected plan',
      reference,
    );
  const first = plan.lines
    .filter((line) => line.deadline_status !== 'expired')
    .sort((a, b) => a.order_deadline.localeCompare(b.order_deadline))[0];
  const largest = plan.allocation.by_destination[0];
  const answer = /first|deadline|purchase/.test(question)
    ? first
      ? `**Earliest purchase deadline**\n\n- ${first.product_name} is due by ${first.order_deadline}.\n- Check Buy plan for other lines with that deadline.`
      : 'This plan has no recommended purchases.'
    : `**Destination allocation**\n\nThe plan spreads ${formatINR(plan.metrics.spend)} across ${formatNumber(plan.allocation.by_destination.length)} destinations.${
        largest
          ? `\n\n- ${largest.label} has the largest allocation at ${formatPct(largest.spend / plan.metrics.spend)} of spend.\n- The plan diagnostics show the limits the allocation reached.`
          : ''
      }`;
  return reply(answer, 'get_plan', `Looked up plan ${plan.plan_id}`, reference);
}

export function assistantHandler(
  mode: 'ready' | 'limited' | 'busy' | 'unconfigured' = 'ready',
  pause = () => Promise.resolve(),
) {
  return http.post<
    Record<string, string>,
    ChatInput,
    AssistantResponse | Problem
  >('*/api/v1/assistant/chat', async ({ request }) => {
    await pause();
    if (mode !== 'ready') {
      const status = mode === 'limited' ? 429 : 503;
      const detail =
        mode === 'limited'
          ? 'Assistant rate limit exceeded: client per minute.'
          : mode === 'busy'
            ? 'The Assistant is busy. Try again shortly.'
            : 'The Assistant is not configured on this server.';
      return HttpResponse.json<Problem>(
        {
          type: 'about:blank',
          status,
          title: status === 429 ? 'Too Many Requests' : 'Service Unavailable',
          detail,
        },
        {
          status,
          headers: {
            ...(status === 429 && { 'Retry-After': '60' }),
            'Content-Type': 'application/problem+json',
          },
        },
      );
    }
    const input = requestSchema.safeParse(
      await request.json().catch(() => null),
    );
    if (!input.success)
      return HttpResponse.json<Problem>(
        {
          type: 'about:blank',
          status: 422,
          title: 'Invalid Assistant request',
          detail: 'Check messages and context.',
        },
        { status: 422 },
      );
    return HttpResponse.json<AssistantResponse>({
      ...groundedReply(input.data),
      endpoint_slot: 1,
      as_of: meta.dataset.as_of,
      simulated: meta.dataset.simulated,
    });
  });
}
