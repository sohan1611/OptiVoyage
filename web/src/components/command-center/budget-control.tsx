import { Amount } from '@/components/ui/amount';
import { useState } from 'react';
import { Zap } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { formatExactINR, formatINR } from '@/lib/format';
import { MIN_BUDGET, MAX_BUDGET } from '@/lib/planning-preferences';
import { validateBudget } from './budget';

const limitFormat = { compact: true, decimals: 0 } as const;
const presets = [10_000_000, 25_000_000, 50_000_000, 100_000_000];
const asInput = (value: number) =>
  formatINR(value, { compact: false, decimals: 2 });

export function BudgetControl({
  budget,
  pending,
  disabled = false,
  onOptimize,
  serverError,
  serverIssue,
}: {
  budget: number;
  pending: boolean;
  disabled?: boolean;
  onOptimize: (budget: number) => void;
  serverError?: string;
  serverIssue: Error | null;
}) {
  const [draft, setDraft] = useState<string | null>(null);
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
    <Card className="w-full max-w-[600px] rounded-[28px] p-3 sm:p-3.5">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (disabled || pending || error || result.value === null) return;
          setDraft(asInput(result.value));
          onOptimize(result.value);
        }}
        className="flex flex-col gap-3 sm:flex-row sm:items-center"
      >
        <div
          className="grid shrink-0 grid-cols-4 gap-2 sm:w-[244px] sm:grid-cols-3"
          aria-label="Budget presets"
        >
          {presets.map((value) => (
            <Button
              key={value}
              type="button"
              size="sm"
              variant="outline"
              aria-pressed={value === budget}
              title={formatExactINR(value)}
              className={cn(
                'group/amount-button h-8 rounded-full border-transparent bg-canvas-strip px-3 text-xs font-semibold',
                value === budget &&
                  'bg-navy text-navy-foreground hover:bg-navy',
              )}
              onClick={() => edit(asInput(value))}
              disabled={pending || disabled}
            >
              {<Amount value={value} withinButton />}
            </Button>
          ))}
        </div>
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <Label htmlFor="plan-budget" className="sr-only">
            Maximum buy budget
          </Label>
          <Input
            id="plan-budget"
            className="h-9 min-w-[150px] flex-1 rounded-full border-transparent bg-canvas-strip px-4 font-medium tabular-nums"
            value={text}
            disabled={disabled}
            onChange={(event) => edit(event.target.value)}
            onBlur={() => {
              if (result.value !== null) setDraft(asInput(result.value));
            }}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? 'budget-error' : 'budget-help'}
            autoComplete="off"
          />
          <Button
            type="submit"
            className="h-9 rounded-full px-4"
            disabled={disabled || pending || Boolean(error)}
          >
            <Zap aria-hidden="true" />
            {pending ? 'Optimizing…' : 'Optimize'}
          </Button>
        </div>
      </form>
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
    </Card>
  );
}
