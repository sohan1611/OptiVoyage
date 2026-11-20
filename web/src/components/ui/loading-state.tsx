import type { ReactNode } from 'react';
import { Skeleton } from './skeleton';

export function LoadingState({
  label,
  height = 300,
  children,
}: {
  label: string;
  height?: number;
  children?: ReactNode;
}) {
  return (
    <div role="status" aria-label={'Loading ' + label} className="space-y-3">
      {children ?? (
        <>
          <Skeleton className="h-8 w-48 max-w-full" />
          <Skeleton
            className="w-full"
            style={{ height: Math.max(0, height - 44) }}
          />
        </>
      )}
      <span className="sr-only">Loading {label}...</span>
    </div>
  );
}
