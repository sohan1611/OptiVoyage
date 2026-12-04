import { quoteDeadline } from '@/lib/order-deadline';
import type {
  PlanResponse,
  SupplierParams,
  SupplierScorecard,
} from '@/api/types';
import { meta, mockOffers, products } from './fixtures';

const supplierIds = [
  ...new Set(products.map((product) => product.supplier_id)),
];

export function mockSupplier(
  id: string,
  plan?: PlanResponse,
): SupplierScorecard | undefined {
  const catalog = products.filter((product) => product.supplier_id === id);
  const product = catalog[0];
  if (!product) return;
  const offers = mockOffers.filter(
    (offer) =>
      offer.product.supplier_id === id &&
      quoteDeadline(offer.buy_by, meta.dataset.as_of).deadline_status !==
        'expired',
  );
  const range = (values: number[]) =>
    values.length
      ? { min: Math.min(...values), max: Math.max(...values) }
      : null;
  const discounts = offers
    .map((offer) => 1 - 1 / (1 + offer.margin))
    .sort((a, b) => a - b);
  const mid = Math.floor(discounts.length / 2);
  const expiry = offers.map((offer) => offer.buy_by).sort();
  const available_units: SupplierScorecard['available_units'] = {};
  for (const offer of offers) {
    const kind = offer.product.kind;
    available_units[kind] =
      (available_units[kind] ?? 0) + offer.available_units;
  }
  const planLines = plan?.lines.filter((line) => line.supplier_id === id) ?? [];
  const spend = planLines.reduce((sum, line) => sum + line.spend, 0);
  const hasSpend = Boolean(plan?.metrics.spend);
  return {
    supplier_id: id,
    name: product.supplier_name,
    as_of: meta.dataset.as_of,
    destination_ids: [...new Set(catalog.map((item) => item.destination_id))],
    kinds: [...new Set(catalog.map((item) => item.kind))],
    product_count: catalog.length,
    open_offer_count: offers.length,
    median_discount: discounts.length
      ? (discounts[mid]! + discounts[Math.floor((discounts.length - 1) / 2)]!) /
        2
      : null,
    discount_reason: offers.length
      ? null
      : 'No eligible open offers for this supplier.',
    lot_size_range: range(offers.map((offer) => offer.product.lot_size)),
    minimum_order_range: range(offers.map((offer) => offer.product.min_units)),
    typical_offer_lead_weeks: offers.length
      ? offers.reduce(
          (sum, offer) =>
            sum +
            (Date.parse(offer.travel_week) - Date.parse(meta.dataset.as_of)) /
              604_800_000,
          0,
        ) / offers.length
      : null,
    offer_expiry_range: expiry.length
      ? { min: expiry[0]!, max: expiry.at(-1)! }
      : null,
    available_units,
    offer_statistics_reason: offers.length
      ? null
      : 'No eligible open offers for this supplier.',
    observed_fill_rate: null,
    observed_reliability: null,
    reliability_reason:
      'Supplier reliability was not observed in this dataset.',
    payment_terms: product.kind === 'hotel_room' ? 'deferred' : 'prepaid',
    release_days_range: offers.length ? { min: 7, max: 14 } : null,
    refund_share_range: offers.length ? { min: 0.2, max: 0.5 } : null,
    not_modeled: [
      'payment_schedule',
      'supplier_cancellation',
      'additional_release_terms',
    ],
    plan_exposure: plan
      ? {
          plan_id: plan.plan_id,
          spend_share: hasSpend ? spend / plan.metrics.spend : null,
          spend_share_reason: hasSpend
            ? null
            : 'The selected plan has no spend.',
          line_count: planLines.length,
        }
      : null,
    plan_exposure_reason: plan ? null : 'Select a saved plan to see exposure.',
  };
}

export function mockSuppliers(params: SupplierParams, plan?: PlanResponse) {
  return supplierIds
    .map((id) => mockSupplier(id, plan)!)
    .filter(
      (supplier) =>
        (!params.destination_id ||
          supplier.destination_ids.includes(params.destination_id)) &&
        (!params.kind || supplier.kinds.includes(params.kind)),
    );
}
