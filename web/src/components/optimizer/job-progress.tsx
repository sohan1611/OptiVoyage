import { useEffect, useState } from 'react';
import type { JobAccepted } from '@/api/types';
import type { useJob } from '@/api/optimizer-hooks';
import { ApiError } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { formatNumber, formatPct } from '@/lib/format';

export function OptimizerError({
  error,
  retry,
}: {
  error: Error;
  retry: () => void;
}) {
  return (
    <Card role="alert" className="border-destructive/40 p-5">
      <h2 className="font-semibold">
        {error instanceof ApiError ? error.title : 'Optimization failed'}
      </h2>
      <p className="mt-2 text-sm text-subtle">
        {error instanceof ApiError ? error.detail : error.message}
      </p>
      <Button className="mt-4" variant="outline" onClick={retry}>
        Retry
      </Button>
    </Card>
  );
}
export function JobProgress({
  accepted,
  tracker,
  title,
}: {
  accepted: JobAccepted;
  tracker: ReturnType<typeof useJob>;
  title: string;
}) {
  const [started] = useState(() => Date.now());
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!tracker.isRunning) return;
    const timer = setInterval(
      () => setElapsed(Math.floor((Date.now() - started) / 1000)),
      1000,
    );
    return () => clearInterval(timer);
  }, [started, tracker.isRunning]);
  const progress = tracker.progress;
  return (
    <Card role="region" aria-label={title} className="border-info/30 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">{title}</h2>
        <span className="font-mono text-sm">
          {formatNumber(elapsed)} s elapsed
        </span>
      </div>
      <p role="status" className="mt-3 text-sm">
        {progress?.status ?? 'queued'} · {formatPct(progress?.progress ?? 0, 0)}{' '}
        · {progress?.message ?? 'Waiting for job updates'}
      </p>
      <progress
        className="mt-4 h-2 w-full accent-primary"
        aria-label={title + ' progress'}
        value={progress?.progress ?? 0}
        max={1}
      />
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <span className="text-xs text-subtle">
          {tracker.polling ? 'Polling every second' : 'Live progress'}
        </span>
        {tracker.isRunning && (
          <Button
            variant="outline"
            size="sm"
            disabled={tracker.cancel.isPending}
            onClick={() => tracker.cancel.mutate()}
          >
            {tracker.cancel.isPending ? 'Cancelling…' : 'Cancel'}
          </Button>
        )}
      </div>
      {tracker.cancel.error && (
        <div className="mt-3">
          <OptimizerError
            error={tracker.cancel.error}
            retry={() => tracker.cancel.mutate()}
          />
        </div>
      )}
      <span className="sr-only">{accepted.job_id}</span>
    </Card>
  );
}
