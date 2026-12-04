import type { ReactNode } from 'react';
import { OrderDeadline } from '@/components/ui/order-deadline';
import { quoteDeadline } from '@/lib/order-deadline';
import { planLabel, usePlanLibrary } from '@/lib/plan-library';
import { format, parseISO } from 'date-fns';
import type { Destination, SupplierScorecard } from '@/api/types';
import { formatNumber, formatPct } from '@/lib/format';
import { availableUnits, kindLabel } from './labels';

const date = (value: string) => format(parseISO(value), 'dd MMM yyyy');
const range = <T,>(
  value: { min: T; max: T } | null,
  display: (item: T) => string,
) => (value ? display(value.min) + ' – ' + display(value.max) : null);

const notModelledLabels: Record<string, string> = {
  payment_schedule: 'Payment schedule',
  supplier_cancellation: 'Supplier cancellation terms',
  additional_release_terms: 'Additional release terms',
};

export function SupplierScorecardDetails({
  supplier,
  destinations,
}: {
  supplier: SupplierScorecard;
  destinations: Destination[];
}) {
  const noOffers = supplier.offer_statistics_reason;
  const exposure = supplier.plan_exposure;
  const entry = usePlanLibrary((state) =>
    state.entries.find((item) => item.id === exposure?.plan_id),
  );
  const expiries = supplier.offer_expiry_range;
  const dates = expiries
    ? [...new Set([expiries.min, expiries.max])].map((monday) =>
        quoteDeadline(monday, supplier.as_of),
      )
    : [];
  const fields: [string, ReactNode, (string | null)?][] = [
    ['Open offers', formatNumber(supplier.open_offer_count)],
    ['Available inventory', availableUnits(supplier.available_units), noOffers],
    [
      'Selected plan',
      exposure ? planLabel(exposure.plan_id, entry) : null,
      supplier.plan_exposure_reason,
    ],
    [
      'Share of plan spend',
      exposure?.spend_share == null ? null : formatPct(exposure.spend_share),
      exposure?.spend_share_reason ?? supplier.plan_exposure_reason,
    ],
    [
      'Plan lines',
      exposure ? formatNumber(exposure.line_count) : null,
      supplier.plan_exposure_reason,
    ],
    ['Payment terms', supplier.payment_terms],
    [
      'Release window (days)',
      range(supplier.release_days_range, formatNumber),
      noOffers,
    ],
    [
      'Refund share range',
      range(supplier.refund_share_range, formatPct),
      noOffers,
    ],
    ['Supplier ID', supplier.supplier_id],
    ['As of', date(supplier.as_of)],
    [
      'Destinations',
      supplier.destination_ids
        .map(
          (id) =>
            destinations.find(
              (destination) => destination.destination_id === id,
            )?.name ?? id,
        )
        .join(', '),
    ],
    ['Inventory kinds', supplier.kinds.map(kindLabel).join(', ')],
    ['Catalog products', formatNumber(supplier.product_count)],
    [
      'Median discount',
      supplier.median_discount == null
        ? null
        : formatPct(supplier.median_discount),
      supplier.discount_reason,
    ],
    [
      'Lot size range (units)',
      range(supplier.lot_size_range, formatNumber),
      noOffers,
    ],
    [
      'Minimum order range (units)',
      range(supplier.minimum_order_range, formatNumber),
      noOffers,
    ],
    [
      'Typical quote lead (weeks)',
      supplier.typical_offer_lead_weeks == null
        ? null
        : formatNumber(supplier.typical_offer_lead_weeks, 1),
      noOffers,
    ],
    [
      'Order by range',
      dates.length ? (
        <div className="grid justify-items-end gap-1">
          {dates.map(({ order_deadline, deadline_status }) => (
            <OrderDeadline
              key={order_deadline}
              date={order_deadline}
              status={deadline_status}
            />
          ))}
        </div>
      ) : null,
      noOffers,
    ],
    [
      'Observed fill rate',
      supplier.observed_fill_rate == null
        ? null
        : formatPct(supplier.observed_fill_rate),
      supplier.reliability_reason,
    ],
    [
      'Observed reliability',
      supplier.observed_reliability == null
        ? null
        : formatPct(supplier.observed_reliability),
      supplier.reliability_reason,
    ],
  ];
  return (
    <div className="space-y-5">
      <dl className="space-y-3 text-sm">
        {fields.map(([label, value, reason]) => (
          <div key={label} className="grid grid-cols-2 gap-3 border-b pb-2">
            <dt className="text-subtle">{label}</dt>
            <dd className="min-w-0 text-right font-medium wrap-anywhere">
              {value || reason || '—'}
            </dd>
          </div>
        ))}
      </dl>
      <section aria-label="Not modelled">
        <h3 className="font-semibold">Not modelled</h3>
        {supplier.not_modeled.length ? (
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-subtle">
            {supplier.not_modeled.map((entry) => (
              <li key={entry}>{notModelledLabels[entry] ?? entry}</li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-subtle">
            No unmodelled terms were listed.
          </p>
        )}
      </section>
    </div>
  );
}
