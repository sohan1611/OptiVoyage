import { useId } from 'react';
import { format, parseISO } from 'date-fns';
import { Link } from '@tanstack/react-router';
import type { PlanFinancials } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import { MetricStrip } from '@/components/ui/metric-strip';
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatExactINR } from '@/lib/format';
import { buildCashFlowOption } from './cash-flow-option';

const summaryFields = {
  budget: 'Budget',
  committed_capital: 'Committed capital',
  remaining_budget: 'Remaining budget',
  expected_revenue: 'Expected revenue',
  expected_cost: 'Expected cost',
  expected_salvage: 'Expected salvage',
  expected_refunds: 'Expected refunds',
  expected_profit: 'Expected profit',
} satisfies Record<keyof PlanFinancials['summary'], string>;

const summaryEntries = Object.entries(summaryFields) as [
  keyof typeof summaryFields,
  string,
][];
const metricAmountSize =
  '[&>section>div:nth-child(2)]:text-base sm:[&>section>div:nth-child(2)]:text-xl';
const money = (value: number) => (
  <span className="tabular-nums">{formatExactINR(value)}</span>
);
const shortDate = (date: string) => format(parseISO(date), 'dd MMM yyyy');

function Payments({ payments }: Pick<PlanFinancials, 'payments'>) {
  const total = payments.reduce((sum, row) => sum + row.amount, 0);
  return (
    <section className="min-w-0 space-y-3 border-t pt-4">
      <h2 className="text-lg font-semibold">Payments</h2>
      {payments.length ? (
        <Table aria-label="Plan payments">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Supplier</TableHead>
              <TableHead scope="col">Terms</TableHead>
              <TableHead scope="col">Due date</TableHead>
              <TableHead scope="col" className="text-right">
                Amount (INR)
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {payments.map((row) => (
              <TableRow key={row.supplier_id + '/' + (row.due_date ?? '')}>
                <TableHead scope="row">{row.supplier_name}</TableHead>
                <TableCell>
                  {row.terms === 'prepaid'
                    ? 'Prepaid'
                    : row.terms === 'deferred'
                      ? 'Deferred'
                      : '—'}
                </TableCell>
                <TableCell>
                  {row.due_date ? (
                    <time className="whitespace-nowrap" dateTime={row.due_date}>
                      {shortDate(row.due_date)}
                    </time>
                  ) : (
                    <>
                      <p>Not scheduled</p>
                      {row.reason && (
                        <p className="mt-1 text-xs text-subtle">{row.reason}</p>
                      )}
                    </>
                  )}
                </TableCell>
                <TableCell className="text-right whitespace-nowrap">
                  {money(row.amount)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
          <TableFooter>
            <TableRow>
              <TableHead scope="row" colSpan={3}>
                Total payments
              </TableHead>
              <TableCell className="text-right whitespace-nowrap">
                {money(total)}
              </TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      ) : (
        <p className="text-sm text-subtle">
          This plan has no supplier payments. Total payments {money(total)}.
        </p>
      )}
    </section>
  );
}

export function FinancialsReport({
  financials,
}: {
  financials: PlanFinancials;
}) {
  const noteId = useId();
  const {
    summary,
    reconciliation,
    not_modeled: reasons,
    realized,
    realized_reason,
    payments,
    cash_flow,
  } = financials;
  const unmodelled = summaryEntries.filter(
    ([field]) => summary[field] === null,
  );
  const plan = useId();
  return (
    <>
      <section aria-labelledby={plan} className="space-y-3 border-t pt-4">
        <h2 id={plan} className="text-lg font-semibold">
          Projected plan economics
        </h2>
        <MetricStrip
          label="Projected financials"
          className={`lg:grid-cols-4 ${metricAmountSize}`}
          metrics={summaryEntries.map(([field, label]) => ({
            label,
            value:
              summary[field] === null ? (
                <span aria-describedby={noteId + field}>Not modelled</span>
              ) : (
                money(summary[field])
              ),
            detail: 'Projected',
          }))}
        />
        {unmodelled.length > 0 && (
          <ul
            aria-label="Financial modelling notes"
            className="space-y-1 text-xs text-subtle"
          >
            {unmodelled.map(([field, label]) => (
              <li key={field} id={noteId + field}>
                <span className="font-medium">{label}.</span>{' '}
                {reasons[field] ?? 'The plan does not model this value.'}
              </li>
            ))}
          </ul>
        )}
        <div className="space-y-1 text-sm text-subtle">
          <p className="break-words">
            <span className="font-medium text-foreground">Reconciliation.</span>{' '}
            {reconciliation.identity}
          </p>
          <p>
            Basis adjustment {money(reconciliation.basis_adjustment)}.{' '}
            {reconciliation.basis_adjustment_reason}
          </p>
          <p>Difference = {money(reconciliation.difference)}</p>
        </div>
      </section>

      <section className="min-w-0 space-y-3 border-t pt-4">
        <h2 className="text-lg font-semibold">Realized</h2>
        {realized ? (
          <>
            <p className="text-sm text-subtle">
              <Link
                to="/app/live-ops"
                search={{ session: realized.session_id }}
                className="font-medium break-all text-info underline underline-offset-4"
              >
                Session {realized.session_id}
              </Link>
              {' · Revealed week '}
              <time dateTime={realized.revealed_week}>
                {shortDate(realized.revealed_week)}
              </time>
            </p>
            <MetricStrip
              label="Realized financials"
              className={`lg:grid-cols-3 ${metricAmountSize}`}
              metrics={[
                { label: 'Cost', value: money(realized.cost) },
                { label: 'Revenue', value: money(realized.revenue) },
                { label: 'Profit', value: money(realized.profit) },
              ]}
            />
          </>
        ) : (
          <p className="text-sm text-subtle">
            {realized_reason ??
              'No realized session totals are available for this plan.'}
          </p>
        )}
      </section>

      <Payments payments={payments} />

      <section className="min-w-0 space-y-3 border-t pt-4">
        <h2 className="text-lg font-semibold">Cash-flow calendar</h2>
        <p className="text-sm text-subtle">
          All weeks are projected. Unscheduled payments are reserved in the
          decision week.
        </p>
        {cash_flow.length ? (
          <EChart
            ariaLabel="Projected weekly cash flow"
            summary="Projected weekly outflows and inflows in INR, with the running balance after each week."
            option={buildCashFlowOption(cash_flow)}
          />
        ) : (
          <p className="text-sm text-subtle">
            There are no cash-flow weeks for this plan.
          </p>
        )}
      </section>
    </>
  );
}
