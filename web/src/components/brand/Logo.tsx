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
      <img
        src="/brand/logo-mark.png"
        srcSet="/brand/logo-mark.png 1x, /brand/logo-mark@2x.png 2x"
        width={size}
        height={size}
        alt={markOnly ? 'OptiVoyage' : 'OptiVoyage mark'}
        decoding="async"
        className="shrink-0 object-contain"
      />
      {!markOnly && (
        <span className="font-display text-xl font-bold tracking-[-0.02em]">
          OptiVoyage
        </span>
      )}
    </span>
  );
}
