import { useRef } from 'react';
import { format, parseISO } from 'date-fns';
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
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { formatINR, formatNumber, formatPct } from '@/lib/format';

export function OpportunityDetails({
  item,
  onClose,
  restoreFocus,
}: {
  item: OpportunityPage['items'][number] | null;
  onClose: () => void;
  restoreFocus: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const fields: [string, string][] = item
    ? [
        ['Destination', item.destination_name],
        ['Kind', item.kind === 'hotel_room' ? 'Hotel room' : 'Flight block'],
        ['Travel week', format(parseISO(item.travel_week), 'dd MMM yyyy')],
        ['Score', formatNumber(item.score, 2)],
        ['P50 demand', formatNumber(item.demand_p50)],
        ['Demand gap', formatNumber(item.demand_gap)],
        ['Unit cost', formatINR(item.unit_cost, { compact: false })],
        ['Market rate', formatINR(item.market_rate, { compact: false })],
        ['Discount', formatPct(item.rate_discount)],
        ['Margin per unit', formatINR(item.margin, { compact: false })],
        ['Sell-through probability', formatPct(item.sell_through_probability)],
        ['Product ID', item.product_id],
        ['Item ID', item.item_id],
      ]
    : [];
  return (
    <Sheet
      open={Boolean(item)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <SheetContent
        className="w-[min(30rem,calc(100vw-2rem))]"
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
            <TooltipProvider>
              <Tooltip>
                <TooltipTrigger asChild>
                  <span
                    tabIndex={0}
                    role="button"
                    aria-disabled="true"
                    className="inline-flex rounded-md"
                    aria-label="Plan editing arrives with Optimizer Studio"
                  >
                    <Button disabled className="pointer-events-none">
                      Add to plan
                    </Button>
                  </span>
                </TooltipTrigger>
                <TooltipContent>
                  Plan editing arrives with Optimizer Studio
                </TooltipContent>
              </Tooltip>
            </TooltipProvider>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
