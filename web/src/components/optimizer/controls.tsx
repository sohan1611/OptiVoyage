import { Amount } from '@/components/ui/amount';
import { useState } from 'react';
import type { PlanFieldErrors } from '@/api/plan-validation';
import type { Destination, PlanRequest } from '@/api/types';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Slider } from '@/components/ui/slider';
import { formatExactINR, formatNumber, formatPct } from '@/lib/format';
import { budgetLimitMessage } from '@/components/command-center/budget';
import {
  budgetToSlider,
  sliderToBudget,
  MIN_BUDGET,
  MAX_BUDGET,
} from './budget';

type Props = {
  request: PlanRequest;
  destinations: Destination[];
  onChange: (patch: Partial<PlanRequest>) => void;
  onExact: () => void;
  onBudgetInvalid: (invalid: boolean) => void;
  fieldErrors: PlanFieldErrors;
  exactDisabled: boolean;
  readOnly?: boolean;
};
export function OptimizerControls({
  request,
  destinations,
  onChange,
  onExact,
  onBudgetInvalid,
  fieldErrors,
  exactDisabled,
  readOnly = false,
}: Props) {
  const [draft, setDraft] = useState<{ budget: number; text: string }>();
  const budgetText =
    draft?.budget === request.budget ? draft.text : String(request.budget);
  const numericBudget = Number(budgetText);
  const budgetInvalid =
    budgetText === '' ||
    !Number.isFinite(numericBudget) ||
    numericBudget < MIN_BUDGET ||
    numericBudget > MAX_BUDGET;
  return (
    <Card
      appearance="section"
      className="self-start"
      data-guided-demo="planning-controls"
    >
      <h2 className="mb-5 text-lg font-semibold tracking-tight">
        Planning controls
      </h2>
      <fieldset className="space-y-6" disabled={readOnly}>
        <div>
          <Label htmlFor="optimizer-budget">Maximum budget (₹)</Label>
          <p className="my-2 font-mono text-xl font-semibold">
            {<Amount value={request.budget} />}
          </p>
          <Slider
            disabled={readOnly}
            aria-label="Maximum budget"
            aria-valuetext={formatExactINR(request.budget)}
            min={0}
            max={1000}
            step={1}
            value={[budgetToSlider(request.budget)]}
            onValueChange={([position]) => {
              if (position !== undefined) {
                setDraft(undefined);
                onBudgetInvalid(false);
                onChange({ budget: sliderToBudget(position) });
              }
            }}
          />
          <div className="mt-1 mb-3 flex justify-between text-xs text-subtle">
            <span>{<Amount value={MIN_BUDGET} />}</span>
            <span>{<Amount value={MAX_BUDGET} />}</span>
          </div>
          <Input
            id="optimizer-budget"
            type="number"
            inputMode="numeric"
            min={MIN_BUDGET}
            max={MAX_BUDGET}
            step="any"
            value={budgetText}
            aria-invalid={budgetInvalid || Boolean(fieldErrors.budget)}
            aria-describedby="optimizer-budget-help"
            className="font-mono"
            onChange={(event) => {
              const text = event.target.value;
              const value = Number(text);
              const valid =
                text !== '' &&
                Number.isFinite(value) &&
                value >= MIN_BUDGET &&
                value <= MAX_BUDGET;
              setDraft({ budget: valid ? value : request.budget, text });
              onBudgetInvalid(!valid);
              if (valid) onChange({ budget: value });
            }}
          />
          <p
            id="optimizer-budget-help"
            className={
              budgetInvalid || fieldErrors.budget
                ? 'mt-2 text-xs text-destructive'
                : 'mt-2 text-xs text-subtle'
            }
          >
            {budgetInvalid
              ? budgetLimitMessage
              : (fieldErrors.budget ?? 'Rupees · logarithmic slider')}
          </p>
        </div>
        <div>
          <p className="mb-3 text-sm font-medium">
            Risk appetite λ{' '}
            <span className="float-right font-mono">
              {formatNumber(request.risk_aversion, 2)}
            </span>
          </p>
          <Slider
            disabled={readOnly}
            aria-label="Risk appetite λ"
            aria-describedby={
              fieldErrors.risk_aversion ? 'optimizer-risk-error' : undefined
            }
            aria-valuetext={formatNumber(request.risk_aversion, 2)}
            min={0}
            max={Math.max(2, request.risk_aversion)}
            step={0.05}
            value={[request.risk_aversion]}
            onValueChange={([value]) => {
              if (value !== undefined) onChange({ risk_aversion: value });
            }}
          />
          <FieldError
            id="optimizer-risk-error"
            message={fieldErrors.risk_aversion}
          />
          <p className="mt-2 flex justify-between gap-2 text-xs text-subtle">
            <span>Profit-seeking</span>
            <span aria-hidden="true">↔</span>
            <span>Risk-averse</span>
          </p>
        </div>
        <div>
          <Label htmlFor="optimizer-alpha">Tail confidence α</Label>
          <select
            id="optimizer-alpha"
            aria-invalid={Boolean(fieldErrors.alpha)}
            aria-describedby={
              fieldErrors.alpha ? 'optimizer-alpha-error' : undefined
            }
            className="mt-2 h-10 w-full rounded-md border bg-card px-3 text-sm"
            value={request.alpha}
            onChange={(event) =>
              onChange({ alpha: Number(event.target.value) })
            }
          >
            {[0.9, 0.95, 0.99].map((alpha) => (
              <option key={alpha} value={alpha}>
                {formatPct(alpha, 0)}
              </option>
            ))}
          </select>
          <FieldError id="optimizer-alpha-error" message={fieldErrors.alpha} />
        </div>
        {(['max_destination_share', 'max_supplier_share'] as const).map(
          (field) => {
            const label =
              field === 'max_destination_share'
                ? 'Destination cap'
                : 'Supplier cap';
            return (
              <div key={field}>
                <p className="mb-3 text-sm font-medium">
                  {label}
                  <span className="float-right font-mono">
                    {formatPct(request[field], 0)}
                  </span>
                </p>
                <Slider
                  disabled={readOnly}
                  aria-label={label}
                  aria-describedby={
                    fieldErrors[field] ? field + '-error' : undefined
                  }
                  aria-valuetext={formatPct(request[field], 0)}
                  min={0.05}
                  max={1}
                  step={0.05}
                  value={[request[field]]}
                  onValueChange={([value]) => {
                    if (value !== undefined) onChange({ [field]: value });
                  }}
                />
                <FieldError
                  id={field + '-error'}
                  message={fieldErrors[field]}
                />
                <p className="mt-1 text-xs text-subtle">
                  Maximum share of total spend
                </p>
              </div>
            );
          },
        )}
        <div>
          <Label htmlFor="optimizer-kind">Inventory kind</Label>
          <select
            id="optimizer-kind"
            aria-invalid={Boolean(fieldErrors.kinds)}
            aria-describedby={
              fieldErrors.kinds ? 'optimizer-kind-error' : undefined
            }
            className="mt-2 h-10 w-full rounded-md border bg-card px-3 text-sm"
            value={request.kinds?.[0] ?? 'all'}
            onChange={(event) => {
              const value = event.target.value;
              if (value === 'all') onChange({ kinds: null });
              else if (value === 'hotel_room' || value === 'flight_block')
                onChange({ kinds: [value] });
            }}
          >
            <option value="all">Hotels and flights</option>
            <option value="hotel_room">Hotel rooms</option>
            <option value="flight_block">Flight blocks</option>
          </select>
          <FieldError id="optimizer-kind-error" message={fieldErrors.kinds} />
        </div>
        <fieldset
          aria-describedby={
            fieldErrors.destination_ids
              ? 'optimizer-destinations-error'
              : undefined
          }
        >
          <legend className="mb-3 text-sm font-medium">Destinations</legend>
          <FieldError
            id="optimizer-destinations-error"
            message={fieldErrors.destination_ids}
          />
          <label className="mb-3 flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-primary"
              checked={request.destination_ids === null}
              onChange={(event) =>
                onChange({ destination_ids: event.target.checked ? null : [] })
              }
            />
            All destinations
          </label>
          <div className="grid max-h-60 grid-cols-2 gap-x-2 gap-y-3 overflow-auto text-xs">
            {destinations.map((destination) => (
              <label
                key={destination.destination_id}
                className="flex items-center gap-2"
              >
                <input
                  type="checkbox"
                  className="size-4 shrink-0 accent-primary"
                  checked={
                    request.destination_ids === null ||
                    request.destination_ids.includes(destination.destination_id)
                  }
                  onChange={(event) => {
                    const selected =
                      request.destination_ids ??
                      destinations.map((item) => item.destination_id);
                    onChange({
                      destination_ids: event.target.checked
                        ? [...selected, destination.destination_id].sort()
                        : selected.filter(
                            (id) => id !== destination.destination_id,
                          ),
                    });
                  }}
                />
                {destination.name}
              </label>
            ))}
          </div>
        </fieldset>
        <Button
          className="h-auto w-full whitespace-normal"
          disabled={
            exactDisabled || budgetInvalid || Boolean(fieldErrors.budget)
          }
          onClick={onExact}
        >
          Run exact optimization
        </Button>
        <p className="text-xs leading-relaxed text-subtle">
          Changes refresh the fast estimate automatically. Exact optimization
          evaluates portfolio downside across scenarios.
        </p>
      </fieldset>
    </Card>
  );
}

function FieldError({ id, message }: { id: string; message?: string }) {
  return message ? (
    <p id={id} className="mt-1 text-xs text-destructive">
      {message}
    </p>
  ) : null;
}
