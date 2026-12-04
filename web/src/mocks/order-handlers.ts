import { quoteDeadline } from '@/lib/order-deadline';
import { http, HttpResponse } from 'msw';
import { z } from 'zod';
import { format, parseISO, startOfWeek } from 'date-fns';
import type {
  AuditTrail,
  Me,
  OrderAction,
  PlanLine,
  PurchaseOrder,
} from '@/api/types';
import {
  mockApprovalThreshold,
  mockDenied,
  mockMe,
  mockProblem,
} from './identity';
import { meta } from './fixtures';
import { plans } from './optimizer-fixtures';

const orders = new Map<string, PurchaseOrder>();
const receipts = new Map<string, { planId: string; ids: string[] }>();
const audit: AuditTrail['items'] = [];
const asOfWeek = format(
  startOfWeek(parseISO(meta.dataset.as_of), { weekStartsOn: 1 }),
  'yyyy-MM-dd',
);
const submission =
  'Supplier submission is disabled. Approved orders remain procurement decision records.';
const notModelled = [
  'Payment schedule and deposit due dates',
  'Supplier cancellation penalties beyond the recorded refund share',
  'Taxes, fees and currency conversion',
];
const actions = ['submit', 'approve', 'reject', 'cancel'] as const;

export function resetOrderMocks() {
  orders.clear();
  receipts.clear();
  audit.length = 0;
}

function eventTime() {
  return new Date(
    Date.parse('2026-11-20T09:00:00Z') + audit.length * 1000,
  ).toISOString();
}

function appendAudit(
  me: Me,
  order: PurchaseOrder,
  action: string,
  payload: Record<string, unknown>,
) {
  const id = audit.length + 1;
  audit.unshift({
    id,
    at: order.updated_at,
    action,
    entity: 'order',
    entity_id: order.order_id,
    actor: me.user,
    role: me.role,
    payload,
    hash: id.toString(16).padStart(64, '0'),
  });
}

const draftRequest = z.object({ plan_id: z.string().min(1) });
const transition = z.object({
  expected_version: z.number().int().nonnegative().nullable().optional(),
  note: z.string().max(1000).nullable().optional(),
});

function updateOrder(
  order: PurchaseOrder,
  action: OrderAction,
  me: Me,
  body: z.infer<typeof transition>,
) {
  if (body.expected_version != null && body.expected_version !== order.version)
    return mockProblem(
      409,
      'Conflict',
      'expected_version is stale; reload the order and retry.',
    );
  const allowed =
    action === 'submit'
      ? order.state === 'draft'
      : action === 'cancel'
        ? ['draft', 'pending_approval'].includes(order.state)
        : order.state === 'pending_approval';
  if (!allowed)
    return mockProblem(
      409,
      'Conflict',
      'Cannot ' + action + ' an order that is ' + order.state + '.',
    );
  if (
    action === 'approve' &&
    [order.created_by, order.submitted_by].includes(me.user)
  )
    return mockProblem(
      403,
      'Separation of duties',
      'The person who drafted or submitted an order cannot approve it.',
    );
  if (action === 'reject' && !body.note?.trim())
    return mockProblem(
      422,
      'Reason required',
      'Give a reason for rejecting the order.',
    );
  if (
    (action === 'submit' || action === 'approve') &&
    order.lines.some((line) => !line.quote_valid)
  )
    return mockProblem(
      409,
      'Quote expired',
      'One or more offers expired before the as-of week; draft again from a fresh plan.',
    );
  const next: PurchaseOrder = {
    ...order,
    state:
      action === 'submit'
        ? order.requires_approval
          ? 'pending_approval'
          : 'approved'
        : action === 'approve'
          ? 'approved'
          : action === 'reject'
            ? 'rejected'
            : 'canceled',
    submitted_by: action === 'submit' ? me.user : order.submitted_by,
    decided_by:
      action === 'approve' || action === 'reject'
        ? me.user
        : action === 'submit' && !order.requires_approval
          ? 'automatic (below approval threshold)'
          : order.decided_by,
    decision_note: body.note ?? null,
    version: order.version + 1,
    updated_at: eventTime(),
  };
  orders.set(order.order_id, next);
  appendAudit(me, next, action, {
    from: order.state,
    to: next.state,
    note: body.note ?? null,
  });
  return HttpResponse.json(next);
}

function draftForSupplier(
  planId: string,
  lines: PlanLine[],
  me: Me,
): PurchaseOrder {
  const at = eventTime();
  const total = lines.reduce((sum, line) => sum + line.spend, 0);
  const first = lines[0]!;
  return {
    order_id: 'order-' + String(orders.size + 1),
    plan_id: planId,
    supplier_id: first.supplier_id,
    supplier_name: first.supplier_name,
    state: 'draft',
    version: 1,
    total_inr: total,
    approval_threshold_inr: mockApprovalThreshold,
    requires_approval: total >= mockApprovalThreshold,
    lines: lines.map((line) => ({
      line_id: line.line_id,
      offer_id: line.offer_id,
      product_id: line.product_id,
      product_name: line.product_name,
      kind: line.kind,
      destination_id: line.destination_id,
      travel_week: line.travel_week,
      quantity: line.quantity,
      unit_cost: line.unit_cost,
      line_total: line.spend,
      buy_by: line.buy_by,
      ...quoteDeadline(line.buy_by, meta.dataset.as_of),
      quote_valid: line.buy_by >= asOfWeek,
    })),
    payment_terms: first.kind === 'hotel_room' ? 'deferred' : 'prepaid',
    release_days: 14,
    refund_share: 0.35,
    not_modeled: notModelled,
    created_by: me.user,
    created_at: at,
    updated_at: at,
    submitted_by: null,
    decided_by: null,
    decision_note: null,
    supplier_submission: submission,
  };
}

export function createOrderHandlers(pause: () => Promise<void>) {
  return [
    http.get('*/api/v1/me', async ({ request }) => {
      await pause();
      const me = mockMe(request);
      if (
        me.auth_mode === 'accounts' &&
        !me.signed_in &&
        request.headers.has('authorization')
      )
        return mockProblem(
          401,
          'Unauthorized',
          'Sign in with a valid access token.',
        );
      return HttpResponse.json(me);
    }),
    http.get('*/api/v1/orders', async ({ request }) => {
      await pause();
      const query = new URL(request.url).searchParams;
      const plan = query.get('plan_id');
      const state = query.get('state');
      const items = [...orders.values()]
        .reverse()
        .filter(
          (order) =>
            (!plan || order.plan_id === plan) &&
            (!state || order.state === state),
        );
      return HttpResponse.json({ items });
    }),
    http.post('*/api/v1/orders', async ({ request }) => {
      await pause();
      const me = mockMe(request);
      const denied = mockDenied(
        me,
        'order:draft',
        'draft or submit procurement orders',
      );
      if (denied) return denied;
      const body = draftRequest.safeParse(await request.json());
      if (!body.success)
        return mockProblem(422, 'Invalid order draft', 'Choose a saved plan.');
      const planId = body.data.plan_id;
      const plan = plans.get(planId);
      if (!plan)
        return mockProblem(
          404,
          'Plan not found',
          'Choose a plan from the current session.',
        );
      if (!plan.lines.length)
        return mockProblem(
          422,
          'Empty plan',
          'The plan has no buy lines to order.',
        );
      const key = request.headers.get('Idempotency-Key');
      const receipt = key ? receipts.get(key) : undefined;
      if (receipt) {
        if (receipt.planId !== planId)
          return mockProblem(
            409,
            'Conflict',
            'This idempotency key was already used for another plan.',
          );
        return HttpResponse.json({
          items: receipt.ids.map((id) => orders.get(id)!),
        });
      }
      const suppliers = new Map<string, PlanLine[]>();
      for (const line of plan.lines) {
        const supplierLines = suppliers.get(line.supplier_id);
        if (supplierLines) supplierLines.push(line);
        else suppliers.set(line.supplier_id, [line]);
      }
      const items: PurchaseOrder[] = [];
      for (const [supplier_id, lines] of suppliers) {
        const order = draftForSupplier(planId, lines, me);
        orders.set(order.order_id, order);
        items.push(order);
        appendAudit(me, order, 'draft', {
          plan_id: planId,
          supplier_id,
          total_inr: order.total_inr,
        });
      }
      if (key)
        receipts.set(key, { planId, ids: items.map((item) => item.order_id) });
      return HttpResponse.json({ items }, { status: 201 });
    }),
    http.get('*/api/v1/orders/:id', async ({ params }) => {
      await pause();
      const order = orders.get(String(params.id));
      return order
        ? HttpResponse.json(order)
        : mockProblem(
            404,
            'Order not found',
            'Choose an order from the current tenant.',
          );
    }),
    ...actions.map((action) =>
      http.post(
        '*/api/v1/orders/:id/' + action,
        async ({ request, params }) => {
          await pause();
          const me = mockMe(request);
          const approval = action === 'approve' || action === 'reject';
          const denied = mockDenied(
            me,
            approval ? 'order:approve' : 'order:draft',
            approval
              ? 'approve or reject procurement orders'
              : 'draft or submit procurement orders',
          );
          if (denied) return denied;
          const order = orders.get(String(params.id));
          if (!order)
            return mockProblem(
              404,
              'Order not found',
              'Choose an order from the current tenant.',
            );
          const body = transition.safeParse(await request.json());
          if (!body.success)
            return mockProblem(
              422,
              'Invalid order action',
              'Check the note and order version.',
            );
          return updateOrder(order, action, me, body.data);
        },
      ),
    ),
    http.get('*/api/v1/audit', async ({ request }) => {
      await pause();
      const denied = mockDenied(
        mockMe(request),
        'audit:read',
        'read the audit trail',
      );
      if (denied) return denied;
      const query = new URL(request.url).searchParams;
      const entity = query.get('entity');
      const id = query.get('entity_id');
      const limit = Number(query.get('limit') ?? 100);
      if (!Number.isInteger(limit) || limit < 1 || limit > 500)
        return mockProblem(
          422,
          'Invalid audit limit',
          'Choose a limit from 1 to 500.',
        );
      const items = audit
        .filter(
          (entry) =>
            (!entity || entry.entity === entity) &&
            (!id || entry.entity_id === id),
        )
        .slice(0, limit);
      return HttpResponse.json({
        verified: true,
        legacy_entries: 0,
        items,
      } satisfies AuditTrail);
    }),
  ];
}
