import { z } from 'zod';
import { apiEventUrl } from './base-url';
import type { JobAccepted, JobEvent } from './types';

const eventSchema = z.object({
  job_id: z.string(),
  status: z.enum(['queued', 'running', 'succeeded', 'failed', 'cancelled']),
  progress: z.number().min(0).max(1),
  message: z.string(),
  at: z.iso.datetime({ offset: true }),
});

export function isJobFinished(status: JobEvent['status'] | undefined) {
  return (
    status === 'succeeded' || status === 'failed' || status === 'cancelled'
  );
}

/** Opens the contract's named SSE events; malformed or disconnected streams fall back to polling. */
export function subscribeJob(
  accepted: JobAccepted,
  onEvent: (event: JobEvent) => void,
  onFailure: () => void,
): () => void {
  let source: EventSource | undefined;
  let closed = false;
  const close = () => {
    closed = true;
    source?.close();
  };
  const fail = () => {
    if (closed) return;
    close();
    onFailure();
  };
  try {
    source = new EventSource(apiEventUrl(accepted.events_url), {
      withCredentials: false,
    });
    const receive = (event: MessageEvent<string>) => {
      if (closed) return;
      try {
        const parsed = eventSchema.safeParse(JSON.parse(event.data) as unknown);
        if (!parsed.success || parsed.data.job_id !== accepted.job_id) {
          fail();
          return;
        }
        onEvent(parsed.data);
        if (isJobFinished(parsed.data.status)) close();
      } catch {
        fail();
      }
    };
    for (const name of ['progress', 'succeeded', 'failed', 'cancelled'])
      source.addEventListener(name, receive as EventListener);
    source.onerror = fail;
  } catch {
    fail();
  }
  return close;
}
