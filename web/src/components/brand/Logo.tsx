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
        <circle cx="24" cy="24" r="23" className="fill-coral-deep" />
        <circle
          cx="24"
          cy="24"
          r="11"
          className="stroke-white"
          strokeWidth="2.5"
        />
        <path
          d="M28.5 19.5 26 26l-6.5 2.5L22 22z"
          className="fill-white stroke-white"
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
      </svg>
      {!markOnly && (
        <span className="font-display text-xl font-bold tracking-[-0.02em]">
          OptiVoyage
        </span>
      )}
    </span>
  );
}
