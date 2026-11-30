import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

export function MetricStrip({
  label,
  metrics,
  className,
  busy,
  live,
}: {
  label: string;
  metrics: {
    label: string;
    term?: ReactNode;
    value: ReactNode;
    detail?: ReactNode;
  }[];
  className?: string;
  busy?: boolean;
  live?: 'polite';
}) {
  return (
    <div
      role="group"
      aria-label={label}
      aria-busy={busy}
      aria-live={live}
      className={cn('metric-strip', className)}
    >
      {metrics.map(({ label, term, value, detail }) => (
        <section key={label} aria-label={label}>
          <h3 className="text-sm font-medium text-subtle">{term ?? label}</h3>
          <div className="mt-1.5 text-2xl leading-tight font-semibold wrap-anywhere">
            {value}
          </div>
          {detail && <div className="mt-1.5 text-xs text-subtle">{detail}</div>}
        </section>
      ))}
    </div>
  );
}
