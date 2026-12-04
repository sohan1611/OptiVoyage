import { OrderDeadline } from '@/components/ui/order-deadline';
import { SupplierLink } from '@/components/suppliers/supplier-link';
import { useAssistantInventory } from '@/components/assistant/inventory-context';
import { Amount } from '@/components/ui/amount';
import { useRef, type ReactNode } from 'react';
import { format, parseISO } from 'date-fns';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { PlanLine } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import {
  ExcludeOfferButton,
  LockOffer,
  type OfferEdits,
} from './offer-controls';
import { formatNumber, formatPct } from '@/lib/format';

export function LineDetails({
  line,
  onClose,
  offerEdits,
}: {
  line: PlanLine | null;
  onClose: () => void;
  offerEdits?: OfferEdits;
}) {
  const opener = useRef<HTMLElement>(null);
  useAssistantInventory(
    line?.product_id,
    line?.travel_week,
    line?.product_name,
  );
  const fields: [string, ReactNode][] = line
    ? [
        ['Destination', line.destination_name],
        ['Product', line.product_name],
        ['Kind', line.kind === 'hotel_room' ? 'Hotel room' : 'Flight block'],
        [
          'Supplier',
          <SupplierLink id={line.supplier_id} name={line.supplier_name} />,
        ],
        ['Travel week', format(parseISO(line.travel_week), 'dd MMM yyyy')],
        [
          'Order by',
          <OrderDeadline
            date={line.order_deadline}
            status={line.deadline_status}
          />,
        ],
        ['Quantity', formatNumber(line.quantity)],
        ['Lot size', formatNumber(line.lot_size)],
        [
          'Unit cost',
          <Amount value={line.unit_cost} options={{ compact: false }} />,
        ],
        [
          'Sell price',
          <Amount value={line.selling_price} options={{ compact: false }} />,
        ],
        [
          'Salvage value',
          <Amount value={line.salvage_value} options={{ compact: false }} />,
        ],
        ['Spend', <Amount value={line.spend} />],
        ['Expected profit', <Amount value={line.expected_profit} />],
        ['Expected sales', formatNumber(line.expected_sales, 1)],
        ['Sell-through probability', formatPct(line.sell_through_probability)],
        ['Critical ratio', formatPct(line.critical_ratio)],
        ['P10 demand', formatNumber(line.demand_p10)],
        ['P50 demand', formatNumber(line.demand_p50)],
        ['P90 demand', formatNumber(line.demand_p90)],
        ['Line ID', line.line_id],
        ['Product ID', line.product_id],
        ['Destination ID', line.destination_id],
        ['Supplier ID', line.supplier_id],
        ['Offer ID', line.offer_id],
      ]
    : [];
  return (
    <Sheet
      open={Boolean(line)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <SheetContent
        className="w-[min(30rem,calc(100vw-2rem))]"
        closeLabel="Close line details"
        onOpenAutoFocus={() => {
          const focused = document.activeElement;
          opener.current = focused instanceof HTMLElement ? focused : null;
        }}
        onCloseAutoFocus={(event) => {
          if (!opener.current?.isConnected) return;
          event.preventDefault();
          opener.current.focus();
        }}
      >
        <SheetHeader>
          <SheetTitle className="text-xl font-semibold">
            {line?.product_name}
          </SheetTitle>
          <SheetDescription className="mt-2 text-sm text-subtle">
            Buy recommendation · {line?.destination_name}
          </SheetDescription>
        </SheetHeader>
        {line && (
          <div className="px-4 pb-6 sm:px-6">
            <h3 className="mb-3 text-sm font-semibold">
              Why buy this inventory
            </h3>
            <div className="mb-6 flex flex-wrap gap-2 rounded-md bg-parchment p-3">
              {line.reasons.map((reason, index) => (
                <Badge
                  key={`${reason.code}-${index}`}
                  variant="outline"
                  className="leading-relaxed whitespace-normal"
                  title={reason.code}
                >
                  {reason.label}
                </Badge>
              ))}
            </div>
            {offerEdits && (
              <div className="mb-6 space-y-4 border-b pb-4">
                <LockOffer key={line.line_id} line={line} edits={offerEdits} />
                <ExcludeOfferButton
                  offerId={line.offer_id}
                  edits={offerEdits}
                />
              </div>
            )}
            <dl className="space-y-3">
              {fields.map(([label, value]) => (
                <div
                  key={label}
                  className="grid grid-cols-2 gap-3 border-b pb-3 text-sm"
                >
                  <dt className="text-subtle">
                    <GlossaryLabel label={label} />
                  </dt>
                  <dd className="min-w-0 text-right break-words tabular-nums">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
