import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { formatINR } from '@/lib/format';
import { parseBudget } from './budget';

const presets = [10_000_000, 25_000_000, 50_000_000, 100_000_000];
export function BudgetControl({
  budget,
  pending,
  onOptimize,
}: {
  budget: number;
  pending: boolean;
  onOptimize: (budget: number) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState('');
  const text = draft ?? formatINR(budget, { compact: false, decimals: 2 });
  return (
    <Card className="mb-6 min-h-[224px] p-5 sm:min-h-[180px] sm:p-6">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          try {
            const value = parseBudget(text);
            setError('');
            setDraft(formatINR(value, { compact: false, decimals: 2 }));
            onOptimize(value);
          } catch (issue) {
            setError(
              issue instanceof Error ? issue.message : 'Enter a valid budget.',
            );
          }
        }}
      >
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-0 flex-1 sm:max-w-sm">
            <Label htmlFor="plan-budget">Maximum buy budget</Label>
            <Input
              id="plan-budget"
              className="mt-2 font-mono"
              value={text}
              onChange={(event) => {
                setDraft(event.target.value);
                setError('');
              }}
              onBlur={() => {
                try {
                  setDraft(
                    formatINR(parseBudget(text), {
                      compact: false,
                      decimals: 2,
                    }),
                  );
                } catch {
                  /* Keep invalid text available for correction on submission. */
                }
              }}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'budget-error' : 'budget-help'}
              autoComplete="off"
            />
          </div>
          <Button type="submit" disabled={pending}>
            {pending ? 'Optimizing…' : 'Optimize'}
          </Button>
        </div>
        <p id="budget-help" className="mt-2 text-xs text-subtle">
          ₹50 L – ₹25 Cr · Enter rupees, L or Cr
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
        <div className="mt-4 flex flex-wrap gap-2" aria-label="Budget presets">
          {presets.map((value) => (
            <Button
              key={value}
              size="sm"
              variant={value === budget ? 'secondary' : 'outline'}
              aria-pressed={value === budget}
              onClick={() => {
                setDraft(formatINR(value, { compact: false, decimals: 2 }));
                setError('');
              }}
              disabled={pending}
            >
              {formatINR(value)}
            </Button>
          ))}
        </div>
      </form>
    </Card>
  );
}
