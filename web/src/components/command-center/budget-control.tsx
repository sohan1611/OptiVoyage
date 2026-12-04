import { usePlanningStore } from '@/api/planning-store';
import { Amount } from '@/components/ui/amount';
import { useState, type ReactNode } from 'react';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { formatExactINR, formatINR } from '@/lib/format';
import { MIN_BUDGET, MAX_BUDGET } from '@/lib/planning-preferences';
import { validateBudget } from './budget';

const limitFormat = { compact: true, decimals: 0 } as const;
const presets = [10_000_000, 25_000_000, 50_000_000, 100_000_000];
const asInput = formatExactINR;

export function BudgetControl({
  planPicker,
  budget,
  planId,
  pending,
  disabled = false,
  onOptimize,
  serverError,
  serverIssue,
}: {
  planPicker: ReactNode;
  budget: number;
  planId?: string;
  pending: boolean;
  disabled?: boolean;
  onOptimize: (budget: number) => void;
  serverError?: string;
  serverIssue: Error | null;
}) {
  const [initialDraft, setInitialDraft] = useState<string | null>(null);
  const savedDraft = usePlanningStore((state) => state.draft);
  const setPlanDraft = usePlanningStore((state) => state.setDraft);
  const draft = planId
    ? savedDraft?.planId === planId
      ? savedDraft.text
      : null
    : initialDraft;
  const setDraft = (value: string | null) => {
    if (planId)
      setPlanDraft(
        value !== null && validateBudget(value).value !== budget
          ? { planId, text: value }
          : null,
      );
    else setInitialDraft(value);
  };
  const [rejected, setRejected] = useState<Error | null>();
  const text = draft ?? asInput(budget);
  const result = validateBudget(text);
  const error =
    result.error ?? (serverIssue !== rejected ? serverError : undefined);
  const edit = (value: string) => {
    setDraft(value);
    setRejected(serverIssue);
  };
  return (
    <div>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (disabled || pending || error || result.value === null) return;
          setDraft(asInput(result.value));
          onOptimize(result.value);
        }}
        className="flex flex-wrap items-end gap-x-4 gap-y-7 pb-5"
      >
        <div className="w-full sm:w-48">
          <Label htmlFor="plan-budget" className="mb-2 block">
            Maximum buy budget <span aria-hidden="true">(INR)</span>
          </Label>
          <Input
            id="plan-budget"
            className="bg-linen tabular-nums"
            value={text}
            disabled={disabled || pending}
            onChange={(event) => edit(event.target.value)}
            onBlur={() => {
              if (result.value !== null) setDraft(asInput(result.value));
            }}
            aria-invalid={Boolean(error)}
            aria-describedby={
              error ? 'budget-error' : 'budget-help budget-echo'
            }
            autoComplete="off"
          />
          {result.value !== null && (
            <span
              id="budget-echo"
              className="absolute mt-1 block text-xs text-subtle tabular-nums"
            >
              = {formatINR(result.value, { compact: true })}
            </span>
          )}
        </div>
        <div>
          <p id="budget-presets" className="mb-2 text-sm font-medium">
            Budget presets
          </p>
          <div
            role="group"
            className="flex min-h-10 flex-wrap items-center gap-1"
            aria-labelledby="budget-presets"
          >
            {presets.map((value) => (
              <Button
                key={value}
                type="button"
                size="sm"
                variant="outline"
                aria-pressed={value === result.value}
                title={formatExactINR(value)}
                className={cn(
                  'group/amount-button h-10 bg-linen px-2 text-xs font-medium',
                  value === result.value &&
                    'border-ring bg-parchment text-accent-text',
                )}
                onClick={() => edit(asInput(value))}
                disabled={pending || disabled}
              >
                {<Amount value={value} withinButton />}
              </Button>
            ))}
          </div>
        </div>
        <div className="flex max-w-full flex-wrap items-end gap-3">
          {planPicker}
          <Button
            type="submit"
            disabled={disabled || pending || Boolean(error)}
          >
            {pending ? 'Optimizing…' : 'Run optimization'}
          </Button>
        </div>
      </form>
      {planId && draft !== null && (
        <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-subtle">
          <p>
            {result.value === null ? (
              'Unsaved budget.'
            ) : (
              <>Unsaved budget: {formatINR(result.value, { compact: true })}.</>
            )}{' '}
            The selected plan uses {formatINR(budget, { compact: true })}.
          </p>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => edit(asInput(budget))}
          >
            Discard
          </Button>
        </div>
      )}
      <p id="budget-help" className="sr-only">
        <Amount value={MIN_BUDGET} options={limitFormat} /> –{' '}
        <Amount value={MAX_BUDGET} options={limitFormat} />. Enter rupees, L or
        Cr.
      </p>
      {error && (
        <p
          id="budget-error"
          role="alert"
          className="mt-2 px-2 text-sm text-destructive"
        >
          {error}
        </p>
      )}
    </div>
  );
}
