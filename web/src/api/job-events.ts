import { z } from 'zod';
import { apiEventUrl } from './base-url';
import type { JobAccepted, JobEvent } from './types';

const eventSchema = z.object({
  job_id: z.string(),
  status: z.enum([
    'queued',
    'running',
    'succeeded',
    'failed',
    'canceled',
    'expired',
  ]),
  progress: z.number().min(0).max(1),
  message: z.string(),
  at: z.iso.datetime({ offset: true }),
  error: z
    .object({
      type: z.string(),
      title: z.string(),
      status: z.number(),
      detail: z.string().optional(),
      instance: z.string().optional(),
    })
    .nullable()
    .default(null),
});

export function isJobFinished(
  status: JobEvent['status'] | 'expired' | undefined,
) {
  return (
    status === 'succeeded' ||
    status === 'failed' ||
    status === 'canceled' ||
    status === 'expired'
  );
}

/** Reconnects to the named SSE stream after drops, then hands off to job polling. */
export function subscribeJob(
  accepted: JobAccepted,
  onEvent: (event: JobEvent) => void,
  onFailure: () => void,
): () => void {
  let source: EventSource | undefined;
  let reconnect: ReturnType<typeof setTimeout> | undefined;
  let silence: ReturnType<typeof setTimeout> | undefined;
  let attempts = 0;
  let closed = false;
  const disconnect = () => {
    clearTimeout(silence);
    source?.close();
    source = undefined;
  };
  const close = () => {
    closed = true;
    clearTimeout(reconnect);
    disconnect();
  };
  const fallback = () => {
    if (closed) return;
    close();
    onFailure();
  };
  const connect = () => {
    if (closed) return;
    try {
      const connection = new EventSource(apiEventUrl(accepted.events_url), {
        withCredentials: false,
      });
      source = connection;
      const drop = () => {
        if (source !== connection || closed) return;
        disconnect();
        if (attempts === 2) fallback();
        else {
          reconnect = setTimeout(connect, 500 * 2 ** attempts);
          attempts += 1;
        }
      };
      const watchSilence = () => {
        clearTimeout(silence);
        silence = setTimeout(drop, 12_000);
      };
      watchSilence();
      const receive = (event: MessageEvent<string>) => {
        if (source !== connection || closed) return;
        try {
          const parsed = eventSchema.safeParse(
            JSON.parse(event.data) as unknown,
          );
          if (!parsed.success || parsed.data.job_id !== accepted.job_id) {
            fallback();
            return;
          }
          onEvent(parsed.data);
          if (isJobFinished(parsed.data.status)) close();
          else watchSilence();
        } catch {
          fallback();
        }
      };
      for (const name of [
        'progress',
        'succeeded',
        'failed',
        'canceled',
        'expired',
      ])
        connection.addEventListener(name, receive as EventListener);
      connection.onerror = drop;
    } catch {
      fallback();
    }
  };
  connect();
  return close;
}
