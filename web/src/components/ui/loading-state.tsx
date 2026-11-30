import { useEffect, useState, type ReactNode } from 'react';
import { Button } from './button';
import { Skeleton } from './skeleton';

export function LoadingState({
  label,
  height = 300,
  children,
  retry = () => window.location.reload(),
}: {
  label: string;
  height?: number;
  children?: ReactNode;
  retry?: () => void;
}) {
  const [watch, setWatch] = useState({ attempt: 0, timedOut: false });
  useEffect(() => {
    const timer = setTimeout(() => {
      setWatch((current) => ({ ...current, timedOut: true }));
    }, 65_000);
    return () => clearTimeout(timer);
  }, [label, watch.attempt]);

  if (watch.timedOut)
    return (
      <div className="space-y-3 rounded-md border bg-linen p-4">
        <p role="status" className="text-sm">
          Loading {label} is taking longer than expected.
        </p>
        <Button
          variant="outline"
          onClick={() => {
            setWatch((current) => ({
              attempt: current.attempt + 1,
              timedOut: false,
            }));
            retry();
          }}
        >
          Retry {label}
        </Button>
      </div>
    );

  return (
    <div
      role="status"
      aria-label={'Loading ' + label}
      className="space-y-3 border-y py-3"
    >
      {children ?? (
        <>
          <Skeleton className="h-8 w-48 max-w-full" />
          <Skeleton
            className="w-full"
            style={{ height: Math.max(0, height - 44) }}
          />
        </>
      )}
      <span className={children ? 'sr-only' : 'block text-xs text-subtle'}>
        Loading {label}...
      </span>
    </div>
  );
}
