import { Info } from 'lucide-react';
import { Popover } from 'radix-ui';

const definitions: [RegExp, string][] = [
  [
    /\bCVaR/i,
    'Conditional value at risk is average loss in the tail. At 95% confidence it averages the worst 5% of outcomes. Negative loss means a profit in the tail.',
  ],
  [
    /worst[ -]5%/i,
    'Average profit across the lowest 5% of simulated outcomes. Higher values indicate less downside.',
  ],
  [
    /\bWAPE\b/i,
    'Weighted absolute percentage error. It divides total absolute forecast error by total actual demand. Lower is better.',
  ],
  [
    /\bP(?:10|50|90)\b/i,
    'Forecast percentiles. P10, P50 and P90 are the levels at or below which 10%, 50% and 90% of modeled outcomes fall. P50 is the median.',
  ],
  [
    /\boracle\b/i,
    'A hindsight benchmark that uses future demand when making buy decisions. It cannot be deployed.',
  ],
  [
    /sell-through probability/i,
    'Modeled probability of selling the full recommended quantity.',
  ],
  [
    /sell-through/i,
    'Share of inventory sold. Expected sell-through uses projected sales.',
  ],
  [
    /\bROI\b/i,
    'Return on investment. Profit as a percentage of inventory spend; undefined (shown as —) when nothing is bought.',
  ],
  [
    /risk-adjusted (profit|returns)/i,
    'Expected profit minus a downside-risk penalty. A higher risk-aversion setting puts more weight on downside.',
  ],
];

export function GlossaryDefinition({ label }: { label: string }) {
  const definition = definitions.find(([pattern]) => pattern.test(label))?.[1];
  if (!definition) return null;
  return (
    <Popover.Root>
      <Popover.Trigger
        type="button"
        aria-label={`Definition of ${label}`}
        className="ml-1 inline-flex rounded-sm p-0.5 align-middle text-subtle hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
      >
        <Info className="size-3" aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          aria-label={`Definition of ${label}`}
          sideOffset={6}
          collisionPadding={12}
          className="z-50 w-64 max-w-[calc(100vw-1.5rem)] rounded-md border bg-card p-3 text-sm font-normal text-card-foreground shadow-float"
        >
          {definition}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

export function GlossaryLabel({ label }: { label: string }) {
  return (
    <>
      <span>{label}</span>
      <GlossaryDefinition label={label} />
    </>
  );
}
