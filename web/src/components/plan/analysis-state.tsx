import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';

export function AnalysisState({
  error,
  retry,
  label,
}: {
  error: Error | null;
  retry: () => void;
  label: string;
}) {
  return error ? (
    <div role="alert" className="rounded-lg border border-destructive/40 p-5">
      <p className="font-medium">Unable to load {label}</p>
      <p className="mt-2 text-sm text-subtle">{error.message}</p>
      <Button className="mt-3" variant="outline" onClick={retry}>
        Retry {label}
      </Button>
    </div>
  ) : (
    <div role="status" aria-label={`Loading ${label}`} className="space-y-3">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-48 w-full" />
      <span className="sr-only">Loading {label}…</span>
    </div>
  );
}
