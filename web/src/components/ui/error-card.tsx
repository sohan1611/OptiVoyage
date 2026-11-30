import { ApiError } from '@/api/client';
import { Button } from './button';
import { Card } from './card';

export function ErrorCard({
  error,
  title = 'Unable to load this view',
  retry,
  retryLabel = 'Retry',
}: {
  error: Error;
  title?: string;
  retry: () => void;
  retryLabel?: string;
}) {
  return (
    <Card
      role="alert"
      className="min-w-0 rounded-md border-l-2 border-destructive/40 bg-rose-tint px-4 py-4 shadow-none"
    >
      <h2 className="font-semibold text-destructive">
        {error instanceof ApiError ? error.title : title}
      </h2>
      <p className="mt-2 text-sm break-words text-subtle">
        {error instanceof ApiError
          ? (error.detail ?? error.message)
          : error.message}
      </p>
      <Button className="mt-4" variant="outline" onClick={retry}>
        {retryLabel}
      </Button>
    </Card>
  );
}
