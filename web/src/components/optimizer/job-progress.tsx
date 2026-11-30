import { useEffect, useState } from 'react';
import type { JobAccepted } from '@/api/types';
import type { useJob } from '@/api/optimizer-hooks';
import { ErrorCard } from '@/components/ui/error-card';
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
  return <ErrorCard error={error} title="Optimization failed" retry={retry} />;
}
export function JobProgress({
  accepted,
  tracker,
  title,
  restart,
}: {
  accepted: JobAccepted;
  tracker: ReturnType<typeof useJob>;
  title: string;
  restart?: () => void;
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
  const expired = tracker.expired || progress?.status === 'expired';
  const attached = 'attached' in accepted && accepted.attached === true;
  return (
    <Card role="region" aria-label={title} className="border-info/30 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">{title}</h2>
        <span className="font-mono text-sm">
          {formatNumber(elapsed)} s elapsed
        </span>
      </div>
      {attached && (
        <p className="mt-2 text-xs text-subtle">
          An identical request was already running, so this view follows that
          job instead of starting a duplicate.
        </p>
      )}
      <p role="status" className="mt-3 text-sm">
        {expired ? (
          'Expired. The job is no longer available on the demo server.'
        ) : (
          <>
            {progress?.status ?? 'queued'} ·{' '}
            {formatPct(progress?.progress ?? 0, 0)} ·{' '}
            {progress?.message ?? 'Waiting for job updates'}
          </>
        )}
      </p>
      {!expired && (
        <progress
          className="mt-4 h-2 w-full accent-primary"
          aria-label={title + ' progress'}
          value={progress?.progress ?? 0}
          max={1}
        />
      )}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        {tracker.isRunning && (
          <span className="text-xs text-subtle">
            {tracker.polling ? 'Polling every second' : 'Live progress'}
          </span>
        )}
        {expired && restart && tracker.canCancel && (
          <Button variant="outline" size="sm" onClick={restart}>
            Run again
          </Button>
        )}
        {tracker.isRunning && elapsed >= 65 && (
          <div className="flex flex-wrap items-center gap-2">
            <span role="status" className="text-sm">
              Job updates are taking longer than expected.
            </span>
            <Button variant="outline" size="sm" onClick={tracker.retryWatching}>
              Retry job status
            </Button>
          </div>
        )}
        {tracker.isRunning && (
          <Button
            variant="outline"
            size="sm"
            disabled={!tracker.canCancel || tracker.cancel.isPending}
            title={
              !tracker.canCancel
                ? 'Your role does not have permission to cancel analyses.'
                : undefined
            }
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
            retry={() => {
              if (tracker.canCancel) tracker.cancel.mutate();
            }}
          />
        </div>
      )}
      <span className="sr-only">{accepted.job_id}</span>
    </Card>
  );
}
