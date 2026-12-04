import { OrderDeadline } from '@/components/ui/order-deadline';
import { expectedUnsoldCostLabel, tailLossLabel } from '@/lib/glossary';
import { createPortal } from 'react-dom';
import { format, parseISO } from 'date-fns';
import { simulationLabel } from '@/lib/provenance';
import type { MetaResponse, PlanResponse } from '@/api/types';
import { formatExactINR, formatNumber, formatPct } from '@/lib/format';

export function PrintPlan({
  plan,
  meta,
}: {
  plan: PlanResponse;
  meta?: MetaResponse;
}) {
  const metrics = plan.metrics;
  const kpis = [
    ['Budget', formatExactINR(metrics.budget)],
    ['Spend', formatExactINR(metrics.spend)],
    ['Budget utilization', formatPct(metrics.budget_utilization)],
    ['Expected profit', formatExactINR(metrics.expected_profit)],
    ['Expected ROI', formatPct(metrics.expected_roi)],
    ['Sell-through', formatPct(metrics.expected_sell_through)],
    [expectedUnsoldCostLabel, formatExactINR(metrics.expected_unsold_cost)],
    [
      tailLossLabel,
      metrics.cvar_95 == null
        ? 'Unavailable for fast estimates'
        : formatExactINR(metrics.cvar_95),
    ],
    [
      'P(loss)',
      metrics.prob_loss == null
        ? 'Unavailable for fast estimates'
        : formatPct(metrics.prob_loss),
    ],
  ];
  return createPortal(
    <section className="print-plan" aria-hidden="true" data-testid="print-plan">
      <header>
        <h1>OptiVoyage · Buy plan</h1>
        <p>
          {simulationLabel(meta)} ·{' '}
          {plan.request.mode === 'exact' ? 'Exact allocation' : 'Fast estimate'}
        </p>
        <p>
          Plan {plan.plan_id} · {formatNumber(plan.lines.length)}{' '}
          recommendations
        </p>
        <dl>
          {kpis.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </header>
      <table>
        <caption>Full inventory buy plan · Amounts in INR</caption>
        <thead>
          <tr>
            {[
              'Destination',
              'Product',
              'Kind',
              'Travel week',
              'Quantity',
              'Unit cost',
              'Sell price',
              'Spend',
              'Expected profit',
              'Sell-through',
              'Order by',
            ].map((label) => (
              <th key={label} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...plan.lines]
            .sort((a, b) => b.expected_profit - a.expected_profit)
            .map((line) => (
              <tr key={line.line_id} data-print-line-id={line.line_id}>
                <td>{line.destination_name}</td>
                <td>{line.product_name}</td>
                <td>
                  {line.kind === 'hotel_room' ? 'Hotel room' : 'Flight block'}
                </td>
                <td>{format(parseISO(line.travel_week), 'dd MMM yyyy')}</td>
                <td>{formatNumber(line.quantity)}</td>
                <td>{formatExactINR(line.unit_cost)}</td>
                <td>{formatExactINR(line.selling_price)}</td>
                <td>{formatExactINR(line.spend)}</td>
                <td>{formatExactINR(line.expected_profit)}</td>
                <td>{formatPct(line.sell_through_probability)}</td>
                <td>
                  <OrderDeadline
                    date={line.order_deadline}
                    status={line.deadline_status}
                  />
                </td>
              </tr>
            ))}
        </tbody>
      </table>
      {!plan.lines.length && <p>No inventory fits this plan.</p>}
      <p>
        Expected outcomes are estimates. Review demand uncertainty and salvage
        terms before purchasing.
      </p>
    </section>,
    document.body,
  );
}
