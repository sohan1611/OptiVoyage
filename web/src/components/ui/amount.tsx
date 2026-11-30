import { useId, type ReactNode } from 'react';
import { formatExactINR, formatINR, formatSignedINR } from '@/lib/format';
import { usePlanningPreferences } from '@/lib/planning-preferences';

type AmountProps = {
  value: number | null | undefined;
  options?: Parameters<typeof formatINR>[1];
  signed?: boolean;
  withinButton?: boolean;
  children?: ReactNode;
};

export function Amount({
  value,
  options: requested,
  signed,
  withinButton = false,
  children,
}: AmountProps) {
  const description = useId();
  const { number_display } = usePlanningPreferences();
  const options = {
    ...requested,
    compact: requested?.compact ?? number_display === 'compact',
  };
  const display =
    signed && value != null
      ? formatSignedINR(value, options)
      : formatINR(value, options);
  const exact =
    (signed && value != null && value > 0 ? '+' : '') + formatExactINR(value);
  if (display === exact) return <span>{children ?? display}</span>;
  return (
    <span
      tabIndex={withinButton ? undefined : 0}
      title={exact}
      aria-describedby={description}
      className="group/amount relative inline-block rounded-sm"
    >
      {children ?? display}
      <span id={description} hidden>
        Exact amount {exact}
      </span>
      <span
        aria-hidden="true"
        className="pointer-events-none absolute bottom-full left-0 z-20 hidden rounded bg-ink px-2 py-1 text-xs font-normal whitespace-nowrap text-paper group-hover/amount:inline-block group-focus-visible/amount:inline-block group-focus-visible/amount-button:inline-block"
      >
        {exact}
      </span>
    </span>
  );
}
