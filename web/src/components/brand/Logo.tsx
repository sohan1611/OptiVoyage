import { cn } from '@/lib/utils';
export function Logo({
  markOnly = false,
  size = 40,
  className,
}: {
  markOnly?: boolean;
  size?: number;
  className?: string;
}) {
  return (
    <span
      className={cn('inline-flex shrink-0 items-center gap-2.5', className)}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 48 48"
        fill="none"
        role="img"
        aria-label={markOnly ? 'OptiVoyage' : 'OptiVoyage mark'}
        className="shrink-0"
      >
        <circle cx="24" cy="24" r="23" className="fill-coral" />
        <path
          d="M10 30C16 13 32 12 37 20C40 25 30 35 18 34"
          className="stroke-ink"
          strokeWidth="6"
          strokeLinecap="round"
        />
        <path
          d="M10 30C16 13 32 12 37 20C40 25 30 35 18 34"
          className="stroke-blue-tint"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <circle
          cx="34"
          cy="17"
          r="4"
          className="fill-blue stroke-ink"
          strokeWidth="1.5"
        />
      </svg>
      {!markOnly && (
        <span className="font-display text-xl font-bold tracking-[-0.06em]">
          OptiVoyage<span className="text-primary">.</span>
        </span>
      )}
    </span>
  );
}
