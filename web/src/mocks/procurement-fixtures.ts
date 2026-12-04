import { quoteDeadline } from '@/lib/order-deadline';
import { addDays, eachWeekOfInterval, format, parseISO } from 'date-fns';
import type {
  CalendarItem,
  CalendarParams,
  PlanFinancials,
  PlanResponse,
  ProcurementCalendar,
} from '@/api/types';
import { monday } from '@/components/calendar/search';
import { meta, mockOffers } from './fixtures';
import { mockSupplier } from './supplier-fixtures';

const asOf = monday(meta.dataset.as_of)!;
const weekEnd = monday(meta.dataset.horizon_end)!;
const dayOffset = (date: string, days: number) =>
  format(addDays(parseISO(date), days), 'yyyy-MM-dd');
const weeksBetween = (from: string, to: string) =>
  eachWeekOfInterval(
    { start: parseISO(from), end: parseISO(to) },
    { weekStartsOn: 1 },
  ).map((week) => format(week, 'yyyy-MM-dd'));

export function mockCalendar(
  params: CalendarParams,
  plan?: PlanResponse,
): ProcurementCalendar {
  const from = params.from ?? asOf;
  const to = params.to ?? weekEnd;
  const subjects = plan
    ? plan.lines.map((line) => ({
        ...line,
        index: line.demand_p50,
      }))
    : mockOffers.map(
        ({ product, travel_week, offer_id, buy_by, available_units }) => ({
          product_id: product.product_id,
          product_name: product.name,
          destination_id: product.destination_id,
          supplier_id: product.supplier_id,
          travel_week,
          offer_id,
          buy_by,
          index: available_units,
        }),
      );
  const matching = subjects.filter(
    (item) =>
      (!params.destination_id ||
        item.destination_id === params.destination_id) &&
      (!params.supplier_id || item.supplier_id === params.supplier_id),
  );
  const demand = new Map<string, number>();
  const items: CalendarItem[] = [];
  for (const [i, subject] of matching.entries()) {
    const {
      product_id,
      product_name,
      destination_id,
      supplier_id,
      travel_week,
      offer_id,
      buy_by,
      index,
    } = subject;
    demand.set(travel_week, (demand.get(travel_week) ?? 0) + index);
    const provenance = {
      product_id,
      destination_id,
      supplier_id,
      offer_id,
      plan_id: plan?.plan_id,
    };
    const pricing =
      '/app/pricing?' +
      new URLSearchParams({
        product: product_id,
        week: travel_week,
      }).toString();
    const expiry = plan
      ? buy_by
      : i === 0
        ? dayOffset(asOf, -7)
        : i === 2
          ? asOf
          : buy_by;
    const deadline = quoteDeadline(expiry, meta.dataset.as_of);
    const status =
      deadline.deadline_status === 'expired'
        ? 'expired'
        : i === 1
          ? 'stale'
          : deadline.deadline_status === 'upcoming'
            ? 'upcoming'
            : 'due_soon';
    items.push(
      {
        ...provenance,
        id: 'quote-' + offer_id,
        week: monday(expiry)!,
        date: expiry,
        ...deadline,
        kind: 'quote_expiry',
        title: product_name + ' quote',
        detail: 'Supplier quote expires at the end of the date shown.',
        basis: 'catalog',
        status,
        link: pricing,
      },
      {
        ...provenance,
        id: 'buy-' + offer_id,
        week: monday(expiry)!,
        date: expiry,
        ...deadline,
        kind: 'purchase_window',
        title: product_name + ' purchase',
        detail: 'Review the buy window before committing inventory.',
        basis: 'projected',
        status,
        link: plan
          ? '/app/orders?plan=' + encodeURIComponent(plan.plan_id)
          : pricing,
      },
    );
    if (plan)
      items.push({
        ...provenance,
        id: 'release-' + offer_id,
        date: dayOffset(travel_week, -7),
        week: dayOffset(travel_week, -7),
        kind: 'release_deadline',
        order_deadline: null,
        deadline_status: null,
        title: product_name + ' release deadline',
        detail: 'Review remaining inventory under the supplier release terms.',
        basis: 'catalog',
        status: 'upcoming',
        link:
          '/app/suppliers?' +
          new URLSearchParams({
            supplier: supplier_id,
            plan: plan.plan_id,
          }).toString(),
      });
  }
  const weeks = weeksBetween(from, to).map((week) => ({
    week,
    demand_index: demand.get(week) ?? null,
  }));
  const peak = weeks.reduce<(typeof weeks)[number] | undefined>(
    (best, week) =>
      !best || (week.demand_index ?? 0) > (best.demand_index ?? 0)
        ? week
        : best,
    undefined,
  );
  if (peak?.demand_index)
    items.push({
      id: 'peak-' + peak.week,
      date: null,
      week: peak.week,
      kind: 'demand_peak',
      order_deadline: null,
      deadline_status: null,
      title: 'Peak travel week',
      detail: 'Highest median demand in the selected weeks.',
      status: 'upcoming',
      basis: 'projected',
      link: '/app/demand',
    });
  return {
    as_of: asOf,
    timezone: 'Asia/Kolkata',
    from,
    to,
    weeks,
    truncated: false,
    items: items
      .filter(
        ({ week, kind }) =>
          week >= from &&
          week <= to &&
          (!params.kinds?.length || params.kinds.includes(kind)),
      )
      .sort(
        (a, b) =>
          (a.date ?? a.week).localeCompare(b.date ?? b.week) ||
          a.id.localeCompare(b.id),
      ),
  };
}

export function mockTruncatedCalendar(
  params: CalendarParams,
): ProcurementCalendar {
  const calendar = mockCalendar(params);
  return { ...calendar, truncated: true, items: calendar.items.slice(0, 30) };
}

export function mockFinancials(plan: PlanResponse): PlanFinancials {
  const { budget, spend, expected_revenue, expected_profit } = plan.metrics;
  const groups = new Map<string, PlanFinancials['payments'][number]>();
  const receipts = new Map<string, number>();
  const supplierTerms = new Map<string, 'prepaid' | 'deferred' | null>();
  for (const line of plan.lines) {
    if (!supplierTerms.has(line.supplier_id)) {
      const terms = mockSupplier(line.supplier_id)?.payment_terms;
      supplierTerms.set(
        line.supplier_id,
        terms === 'prepaid' || terms === 'deferred' ? terms : null,
      );
    }
    const terms = supplierTerms.get(line.supplier_id) ?? null;
    const due_date = terms === 'prepaid' ? line.buy_by : null;
    const key = line.supplier_id + '/' + (due_date ?? '');
    const payment = groups.get(key) ?? {
      supplier_id: line.supplier_id,
      supplier_name: line.supplier_name,
      terms,
      due_date,
      amount: 0,
      reason: due_date
        ? null
        : 'Deferred payment timing is not modeled by the ledger.',
    };
    payment.amount += line.spend;
    groups.set(key, payment);
    const recovery =
      Math.max(0, line.quantity - line.expected_sales) * line.salvage_value;
    receipts.set(
      line.travel_week,
      (receipts.get(line.travel_week) ?? 0) +
        line.expected_sales * line.selling_price +
        recovery,
    );
  }
  const payments = [...groups.values()].sort(
    (a, b) =>
      (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999') ||
      a.supplier_id.localeCompare(b.supplier_id),
  );
  const lastPayment = payments.at(-1);
  if (lastPayment)
    lastPayment.amount =
      spend - payments.slice(0, -1).reduce((sum, row) => sum + row.amount, 0);
  const outflows = new Map<string, number>();
  let reserve = 0;
  for (const payment of payments) {
    const week = monday(payment.due_date) ?? asOf;
    outflows.set(week, (outflows.get(week) ?? 0) + payment.amount);
    if (!payment.due_date) reserve += payment.amount;
  }
  const dated = [asOf, ...outflows.keys(), ...receipts.keys()].sort();
  let balance = budget;
  const cash_flow: PlanFinancials['cash_flow'] = weeksBetween(
    dated[0]!,
    dated.at(-1)!,
  ).map((week) => {
    const spent = outflows.get(week) ?? 0;
    const received = receipts.get(week) ?? 0;
    balance += received - spent;
    return {
      week,
      basis: 'projected',
      outflows: spent,
      inflows: received,
      unscheduled_outflows: week === asOf ? reserve : 0,
      running_balance: balance,
    };
  });
  const adjustment = expected_profit - (expected_revenue - spend);
  return {
    as_of: asOf,
    currency: 'INR',
    basis: 'projected',
    summary: {
      budget,
      committed_capital: spend,
      remaining_budget: budget - spend,
      expected_revenue,
      expected_profit,
      expected_cost: spend,
      expected_salvage: null,
      expected_refunds: null,
    },
    not_modeled: {
      expected_salvage:
        'Saved line recovery does not reconcile with the unsold inventory totals.',
      expected_refunds: 'The plan does not model a separate refund forecast.',
    },
    reconciliation: {
      identity:
        'expected_revenue - expected_cost + basis_adjustment = expected_profit',
      basis_adjustment: adjustment,
      basis_adjustment_reason: adjustment
        ? 'Residual between saved profit and nominal revenue less acquisition cost.'
        : null,
      difference: 0,
    },
    realized: null,
    realized_reason:
      'No compatible simulated session has been linked to this plan.',
    payments,
    cash_flow,
  };
}
