import { SupplierLink } from '@/components/suppliers/supplier-link';
import { useAssistantInventory } from '@/components/assistant/inventory-context';
import { Amount } from '@/components/ui/amount';
import { useRef, type ReactNode } from 'react';
import { differenceInCalendarDays, format, parseISO } from 'date-fns';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { OpportunityPage } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { formatNumber, formatPct } from '@/lib/format';

const unknown = 'Unknown';

function deadline(buyBy: string | null, asOf?: string) {
  if (!buyBy) return unknown;
  const date = parseISO(buyBy);
  const label = format(date, 'dd MMM yyyy');
  if (!asOf) return label;
  const daysLeft = differenceInCalendarDays(date, parseISO(asOf));
  if (daysLeft < 0) return `${label} (expired)`;
  const weeks = Math.floor(daysLeft / 7);
  return `${label} (${formatNumber(weeks)} ${weeks === 1 ? 'week' : 'weeks'} left)`;
}

export function OpportunityDetails({
  item,
  onClose,
  restoreFocus,
  asOf,
  shortlisted,
  onToggleOffer,
}: {
  item: OpportunityPage['items'][number] | null;
  onClose: () => void;
  restoreFocus: () => void;
  asOf?: string;
  shortlisted: boolean;
  onToggleOffer: (offerId: string) => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useAssistantInventory(
    item?.product_id,
    item?.travel_week,
    item?.product_name,
  );
  const fields: [string, ReactNode][] = item
    ? [
        ['Destination', item.destination_name],
        ['Kind', item.kind === 'hotel_room' ? 'Hotel room' : 'Flight block'],
        ['Travel week', format(parseISO(item.travel_week), 'dd MMM yyyy')],
        ['Score', formatNumber(item.score, 2)],
        ['P50 demand', formatNumber(item.demand_p50)],
        [
          'Demand P10–P90',
          item.demand_p10 == null || item.demand_p90 == null
            ? unknown
            : `${formatNumber(item.demand_p10)}–${formatNumber(item.demand_p90)} units`,
        ],
        [
          'Supplier',
          <SupplierLink id={item.supplier_id} name={item.supplier_name} />,
        ],
        [
          'Available units',
          item.available_units == null
            ? unknown
            : formatNumber(item.available_units),
        ],
        ['Buy by', deadline(item.buy_by, asOf)],
        [
          'Lead weeks',
          item.lead_weeks == null ? unknown : formatNumber(item.lead_weeks),
        ],
        [
          'Unit cost',
          <Amount value={item.unit_cost} options={{ compact: false }} />,
        ],
        [
          'Market rate',
          <Amount value={item.market_rate} options={{ compact: false }} />,
        ],
        ['Discount', formatPct(item.rate_discount)],
        [
          'Margin per unit',
          <Amount value={item.margin} options={{ compact: false }} />,
        ],
        ['Sell-through probability', formatPct(item.sell_through_probability)],
        ['Product ID', item.product_id],
        ['Item ID', item.item_id],
      ]
    : [];
  const components = item?.score_components;
  const factors = [
    [
      'Demand gap',
      components?.demand_gap,
      (value: number) => formatNumber(value, Math.abs(value) < 1 ? 6 : 2),
      'Forecast demand still available to capture, up to offer availability.',
    ],
    [
      'Unit margin',
      components?.unit_margin,
      (value: number) => (
        <Amount value={value} options={{ compact: false, decimals: 2 }} />
      ),
      'Expected selling price less the buy cost per unit.',
    ],
    [
      'Sell-through probability',
      components?.sell_through_probability,
      (value: number) => formatPct(value),
      'Estimated probability of selling the planned quantity.',
    ],
  ] as const;
  return (
    <Sheet
      open={Boolean(item)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <SheetContent
        className="w-[min(30rem,calc(100vw-2rem))]"
        closeLabel="Close opportunity details"
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          heading.current?.focus();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          restoreFocus();
        }}
      >
        <SheetHeader>
          <SheetTitle ref={heading} tabIndex={-1}>
            {item?.product_name}
          </SheetTitle>
          <SheetDescription>
            Opportunity details · {item?.destination_name}
          </SheetDescription>
        </SheetHeader>
        {item && (
          <div className="space-y-6 px-6 pb-8">
            <div>
              <h3 className="mb-3 text-sm font-semibold">
                Why this opportunity
              </h3>
              <div className="flex flex-wrap gap-2">
                {item.reasons.length ? (
                  item.reasons.map((reason, index) => (
                    <Badge
                      key={reason.code + index}
                      variant="info"
                      title={reason.code}
                      className="leading-relaxed whitespace-normal"
                    >
                      {reason.label}
                    </Badge>
                  ))
                ) : (
                  <p className="text-sm text-subtle">
                    No reason labels available.
                  </p>
                )}
              </div>
            </div>
            <section
              aria-labelledby="opportunity-score-heading"
              className="space-y-3"
            >
              <h3
                id="opportunity-score-heading"
                className="text-sm font-semibold"
              >
                Score breakdown
              </h3>
              <p className="text-sm text-subtle">
                Multiply these three terms to get the opportunity score.
              </p>
              <dl className="space-y-2 text-sm">
                {factors.map(([label, value, display, explanation]) => (
                  <div key={label} className="rounded-md border p-2">
                    <dt className="font-medium">
                      <GlossaryLabel label={label} />
                    </dt>
                    <dd>{value == null ? unknown : display(value)}</dd>
                    <dd className="text-xs text-subtle">{explanation}</dd>
                  </div>
                ))}
              </dl>
            </section>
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
            <Button
              variant="outline"
              disabled={!item.offer_id}
              onClick={() => {
                if (item.offer_id) onToggleOffer(item.offer_id);
              }}
            >
              {shortlisted ? 'Remove from shortlist' : 'Add to shortlist'}
            </Button>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
