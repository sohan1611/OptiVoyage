import { useState } from 'react';
import type { SimAlert } from '@/api/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { formatPct } from '@/lib/format';

export function AlertActions({
  alert,
  busy,
  respond,
}: {
  alert: SimAlert;
  busy: boolean;
  respond: (alert: SimAlert, accept: boolean, multiplier?: number) => void;
}) {
  const suggested = alert.kind === 'pickup_surge' ? 1.05 : 0.95;
  const [multiplier, setMultiplier] = useState(String(suggested));
  const value = Number(multiplier);
  const valid =
    multiplier.trim() !== '' &&
    Number.isFinite(value) &&
    value >= 0.5 &&
    value <= 1.5;
  return (
    <form
      className="mt-3 space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy && (alert.recommended_action !== 'reprice' || valid))
          respond(alert, true, value);
      }}
    >
      {alert.recommended_action === 'reprice' && (
        <label className="grid gap-2 text-sm">
          Price multiplier for {alert.product_name} · {alert.travel_week}
          <Input
            type="number"
            min={0.5}
            max={1.5}
            step="any"
            required
            disabled={busy}
            value={multiplier}
            onChange={(event) => setMultiplier(event.target.value)}
          />
          <span className="text-xs text-subtle">
            Suggested: {formatPct(suggested)} of current price. Allowed:
            50–150%; cumulative limits also apply. Expected impact above uses
            the suggested price.
          </span>
        </label>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="sm"
          disabled={busy || (alert.recommended_action === 'reprice' && !valid)}
          aria-label={
            'Accept ' +
            alert.recommended_action.replaceAll('_', ' ') +
            ' for ' +
            alert.product_name
          }
        >
          Accept
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={busy}
          onClick={() => respond(alert, false)}
          aria-label={'Dismiss alert for ' + alert.product_name}
        >
          Dismiss
        </Button>
      </div>
    </form>
  );
}
