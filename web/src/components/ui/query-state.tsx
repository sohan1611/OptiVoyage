import type { ReactNode } from 'react';
import { ErrorCard } from './error-card';
import { LoadingState } from './loading-state';

export type QueryStateProps = {
  error: Error | null;
  retry: () => void;
  label: string;
  height?: number;
  children?: ReactNode;
};

export function QueryState({
  error,
  retry,
  label,
  height = 300,
  children,
}: QueryStateProps) {
  return (
    <div className="min-w-0" style={{ minHeight: height }}>
      {error ? (
        <ErrorCard
          error={error}
          title={'Unable to load ' + label}
          retry={retry}
          retryLabel={'Retry ' + label}
        />
      ) : (
        <LoadingState label={label} height={height} retry={retry}>
          {children}
        </LoadingState>
      )}
    </div>
  );
}
