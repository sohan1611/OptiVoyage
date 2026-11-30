import { useId, useState } from 'react';
import { useOpportunities } from '@/api/hooks';
import type { PlanFieldErrors } from '@/api/plan-validation';
import type { PlanLine, PlanRequest } from '@/api/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { formatNumber } from '@/lib/format';

type OfferFields = Pick<
  PlanRequest,
  'include_offer_ids' | 'exclude_offer_ids' | 'locked_quantities'
>;
export type OfferEdits = {
  request: OfferFields;
  busy: boolean;
  errors: PlanFieldErrors;
  change: (patch: Partial<OfferFields>) => void;
};

function withoutLock(locks: OfferFields['locked_quantities'], offerId: string) {
  const remaining = Object.entries(locks ?? {}).filter(
    ([id]) => id !== offerId,
  );
  return remaining.length ? Object.fromEntries(remaining) : null;
}

export function OfferChips({ edits }: { edits: OfferEdits }) {
  const { request, errors, busy, change } = edits;
  const shortlist = request.include_offer_ids;
  const excluded = request.exclude_offer_ids ?? [];
  const locks = Object.entries(request.locked_quantities ?? {}).filter(
    ([, units]) => units > 0,
  );
  const hasControls =
    shortlist != null || excluded.length > 0 || locks.length > 0;
  if (
    !hasControls &&
    !errors.include_offer_ids &&
    !errors.exclude_offer_ids &&
    !errors.locked_quantities
  )
    return null;
  return (
    <div
      className="space-y-2 text-sm"
      aria-label="Offer controls"
      role="region"
    >
      {hasControls && (
        <ul className="flex flex-wrap gap-2" aria-label="Active offer controls">
          {shortlist != null && (
            <li>
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                aria-label={`Remove shortlist of ${formatNumber(shortlist.length)} offers`}
                onClick={() => change({ include_offer_ids: null })}
              >
                Shortlist: {formatNumber(shortlist.length)} offers{' '}
                <span aria-hidden="true">×</span>
              </Button>
            </li>
          )}
          {excluded.map((offerId) => (
            <li key={offerId} className="min-w-0">
              <Button
                size="sm"
                variant="outline"
                className="h-auto max-w-full break-all whitespace-normal"
                disabled={busy}
                aria-label={`Remove exclusion for ${offerId}`}
                onClick={() =>
                  change({
                    exclude_offer_ids: excluded.filter((id) => id !== offerId),
                  })
                }
              >
                Excluded {offerId} <span aria-hidden="true">×</span>
              </Button>
            </li>
          ))}
          {locks.map(([offerId, units]) => (
            <li key={offerId} className="min-w-0">
              <Button
                size="sm"
                variant="outline"
                className="h-auto max-w-full break-all whitespace-normal"
                disabled={busy}
                aria-label={`Remove quantity lock for ${offerId}`}
                onClick={() =>
                  change({
                    locked_quantities: withoutLock(
                      request.locked_quantities,
                      offerId,
                    ),
                  })
                }
              >
                Locked {formatNumber(units)} units · {offerId}{' '}
                <span aria-hidden="true">×</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
      {[
        ['Shortlist', errors.include_offer_ids],
        ['Exclusions', errors.exclude_offer_ids],
        ['Quantity locks', errors.locked_quantities],
      ].map(
        ([label, error]) =>
          error && (
            <p key={label} className="text-destructive" role="status">
              {label} · {error}
            </p>
          ),
      )}
    </div>
  );
}

export function ExcludeOfferButton({
  offerId,
  edits,
}: {
  offerId: string;
  edits: OfferEdits;
}) {
  const { request, change, busy } = edits;
  const excluded = request.exclude_offer_ids ?? [];
  const locked = (request.locked_quantities?.[offerId] ?? 0) > 0;
  if (excluded.includes(offerId))
    return <span className="text-subtle">Excluded</span>;
  return (
    <div className="space-y-1">
      <Button
        variant="outline"
        size="sm"
        disabled={busy}
        onClick={() =>
          change({
            exclude_offer_ids: [...excluded, offerId],
            ...(locked
              ? {
                  locked_quantities: withoutLock(
                    request.locked_quantities,
                    offerId,
                  ),
                }
              : {}),
          })
        }
      >
        Exclude this offer
      </Button>
      {locked && (
        <p className="text-xs text-subtle">
          Excluding clears this offer’s lock.
        </p>
      )}
    </div>
  );
}

export function LockOffer({
  line,
  edits,
}: {
  line: PlanLine;
  edits: OfferEdits;
}) {
  const inputId = useId();
  const errorId = `${inputId}-error`;
  const { request, change, busy, errors } = edits;
  const { offer_id: offerId, lot_size: lot } = line;
  const [units, setUnits] = useState(
    String(request.locked_quantities?.[offerId] || line.quantity),
  );
  const offers = useOpportunities({ offer_ids: [offerId], limit: 1 });
  const available = offers.data?.items.find(
    (item) => item.offer_id === offerId,
  )?.available_units;
  const max =
    available != null && Number.isFinite(available) ? available : undefined;
  const quantity = Number(units);
  const canLock = max !== undefined && max >= lot && !offers.isError;
  const valid =
    canLock &&
    Number.isInteger(quantity) &&
    quantity >= lot &&
    quantity <= max &&
    quantity % lot === 0;
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (valid && !busy)
          change({
            locked_quantities: {
              ...request.locked_quantities,
              [offerId]: quantity,
            },
          });
      }}
    >
      <label htmlFor={inputId} className="grid gap-1 text-sm font-medium">
        Keep at least this many units
        <Input
          id={inputId}
          type="number"
          min={lot}
          step={lot}
          max={max}
          required
          value={units}
          disabled={!canLock || busy}
          aria-invalid={Boolean(errors.locked_quantities)}
          aria-describedby={errors.locked_quantities ? errorId : undefined}
          onChange={(event) => setUnits(event.target.value)}
        />
      </label>
      <p className="text-xs text-subtle">
        {offers.isPending
          ? 'Checking available units…'
          : max === undefined || offers.isError
            ? 'Available units unknown.'
            : `${formatNumber(max)} units available · Lot size ${formatNumber(lot)} units`}
      </p>
      {offers.isError && (
        <Button
          type="button"
          size="sm"
          variant="ghost"
          onClick={() => void offers.refetch()}
        >
          Retry availability
        </Button>
      )}
      {errors.locked_quantities && (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {errors.locked_quantities}
        </p>
      )}
      <Button size="sm" type="submit" disabled={!valid || busy}>
        Lock quantity and re-plan
      </Button>
    </form>
  );
}
