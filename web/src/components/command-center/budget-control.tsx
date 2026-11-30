import { Amount } from '@/components/ui/amount';
import { useState } from 'react';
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
  onOptimize,
  serverError,
  serverIssue,
}: {
  budget: number;
  pending: boolean;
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
    <Card className="mb-6 min-h-[224px] p-5 sm:min-h-[180px] sm:p-6">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (pending || error || result.value === null) return;
          setDraft(asInput(result.value));
          onOptimize(result.value);
        }}
      >
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1 sm:max-w-sm">
            <Label htmlFor="plan-budget">Maximum buy budget</Label>
            <Input
              id="plan-budget"
              className="mt-2 font-mono"
              value={text}
              onChange={(event) => edit(event.target.value)}
              onBlur={() => {
                if (result.value !== null) setDraft(asInput(result.value));
              }}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'budget-error' : 'budget-help'}
              autoComplete="off"
            />
            <p id="budget-help" className="mt-2 text-xs text-subtle">
              <Amount value={MIN_BUDGET} options={limitFormat} /> –{' '}
              <Amount value={MAX_BUDGET} options={limitFormat} /> · Enter
              rupees, L or Cr
            </p>
            {error && (
              <p
                id="budget-error"
                role="alert"
                className="mt-2 text-sm text-destructive"
              >
                {error}
              </p>
            )}
          </div>
          <Button
            type="submit"
            className="mt-6"
            disabled={pending || Boolean(error)}
          >
            {pending ? 'Optimizing…' : 'Optimize'}
          </Button>
        </div>
        <div className="mt-4 flex flex-wrap gap-2" aria-label="Budget presets">
          {presets.map((value) => (
            <Button
              key={value}
              type="button"
              size="sm"
              variant={value === budget ? 'secondary' : 'outline'}
              aria-pressed={value === budget}
              title={formatExactINR(value)}
              className="group/amount-button"
              onClick={() => edit(asInput(value))}
              disabled={pending}
            >
              {<Amount value={value} withinButton />}
            </Button>
          ))}
        </div>
      </form>
    </Card>
  );
}
