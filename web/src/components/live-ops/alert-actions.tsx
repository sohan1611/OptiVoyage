import { Amount } from '@/components/ui/amount';
import { useState, type ReactNode } from 'react';
import type { SimActionResult, SimAlert } from '@/api/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { formatNumber, formatPct } from '@/lib/format';

export type ActionChoice = { multiplier?: number; allowOverrun: boolean };

const policyText: Record<SimActionResult['budget_policy'], string> = {
  plan_budget:
    'Budget policy: cumulative purchases, including top-ups, stay within the original plan budget.',
  allow_overrun:
    'Budget policy: this top-up may take purchases above the original plan budget.',
};

function signedUnits(value: number) {
  const text = formatNumber(Math.abs(value), Number.isInteger(value) ? 0 : 1);
  return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

/** Lists the projected changes from a dry run so the buyer can confirm before applying. */
function PreviewSummary({ result }: { result: SimActionResult }) {
  const rows: [string, ReactNode][] = [
    ['Net cash flow', <Amount value={result.deltas.cash} signed />],
    [
      'Additional purchase spend',
      <Amount value={result.deltas.spend} signed />,
    ],
    ['Unsold inventory cost', <Amount value={result.deltas.exposure} signed />],
    ['Unsold units', signedUnits(result.deltas.inventory)],
    [
      'Projected profit',
      <Amount value={result.deltas.projected_profit} signed />,
    ],
  ];
  return (
    <div
      role="region"
      aria-label={`Preview for ${result.action.replaceAll('_', ' ')}`}
      className="rounded-md border border-border bg-muted p-3 text-sm"
    >
      <p className="font-medium">Preview — nothing has been applied yet</p>
      <p className="mt-1 text-subtle">{result.message}</p>
      <dl className="mt-2 grid grid-cols-[1fr_auto] gap-x-4 gap-y-1">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-subtle">{label}</dt>
            <dd className="text-right tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-xs text-subtle">
        {policyText[result.budget_policy]}
      </p>
    </div>
  );
}

export function AlertActions({
  alert,
  busy,
  preview,
  onPreview,
  onCancelPreview,
  respond,
}: {
  alert: SimAlert;
  busy: boolean;
  preview: SimActionResult | undefined;
  onPreview: (alert: SimAlert, choice: ActionChoice) => void;
  onCancelPreview: () => void;
  respond: (alert: SimAlert, accept: boolean, choice?: ActionChoice) => void;
}) {
  const suggested = alert.kind === 'pickup_surge' ? 1.05 : 0.95;
  const [multiplier, setMultiplier] = useState(String(suggested));
  const [allowOverrun, setAllowOverrun] = useState(false);
  const value = Number(multiplier);
  const reprice = alert.recommended_action === 'reprice';
  const topUp = alert.recommended_action === 'top_up';
  const valid =
    !reprice ||
    (multiplier.trim() !== '' &&
      Number.isFinite(value) &&
      value >= 0.5 &&
      value <= 1.5);
  const choice: ActionChoice = {
    multiplier: reprice ? value : undefined,
    allowOverrun: topUp && allowOverrun,
  };
  const label = alert.recommended_action.replaceAll('_', ' ');
  return (
    <form
      className="mt-3 space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (busy || !valid) return;
        if (preview) respond(alert, true, choice);
        else onPreview(alert, choice);
      }}
    >
      {reprice && (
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
            onChange={(event) => {
              setMultiplier(event.target.value);
              onCancelPreview();
            }}
          />
          <span className="text-xs text-subtle">
            Suggested: {formatPct(suggested)} of current price. Allowed:
            50–150%; cumulative limits also apply. Expected impact above uses
            the suggested price.
          </span>
        </label>
      )}
      {topUp && (
        <div className="grid gap-1 text-sm">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={allowOverrun}
              disabled={busy}
              onChange={(event) => {
                setAllowOverrun(event.target.checked);
                onCancelPreview();
              }}
            />
            Allow this top-up to exceed the plan budget
          </label>
          {allowOverrun && (
            <p role="note" className="text-xs text-warning">
              Purchases may go above the original plan budget of this session.
              Leave unchecked to keep spend within the plan budget.
            </p>
          )}
        </div>
      )}
      {preview && <PreviewSummary result={preview} />}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="sm"
          disabled={busy || !valid}
          aria-label={
            (preview ? 'Apply ' : 'Preview ') +
            label +
            ' for ' +
            alert.product_name
          }
        >
          {preview ? 'Apply' : 'Preview'}
        </Button>
        {preview ? (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={onCancelPreview}
            aria-label={'Cancel preview for ' + alert.product_name}
          >
            Cancel
          </Button>
        ) : (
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
        )}
      </div>
    </form>
  );
}
