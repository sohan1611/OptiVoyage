import { afterEach, describe, expect, it, vi } from 'vitest';
import { subscribeJob } from './job-events';

class Stream extends EventTarget {
  static connections: Stream[] = [];
  onerror?: () => void;
  close = vi.fn();

  constructor() {
    super();
    Stream.connections.push(this);
  }
}

const accepted = {
  job_id: 'job-a',
  status_url: '/api/v1/jobs/job-a',
  events_url: '/api/v1/jobs/job-a/events',
};
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  Stream.connections = [];
});

describe('job events', () => {
  it('reconnects and eventually hands off a repeatedly dropped stream to polling', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('EventSource', Stream);
    const fallback = vi.fn();
    subscribeJob(accepted, vi.fn(), fallback);
    const first = Stream.connections[0]!;
    first.onerror?.();
    expect(first.close).toHaveBeenCalledOnce();
    expect(fallback).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(500);
    Stream.connections[1]!.onerror?.();
    await vi.advanceTimersByTimeAsync(1000);
    Stream.connections[2]!.onerror?.();
    expect(fallback).toHaveBeenCalledOnce();
  });

  it('accepts progress on a reconnected stream and closes on success', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('EventSource', Stream);
    const event = vi.fn();
    const fallback = vi.fn();
    subscribeJob(accepted, event, fallback);
    Stream.connections[0]!.onerror?.();
    await vi.advanceTimersByTimeAsync(500);
    const second = Stream.connections[1]!;
    second.dispatchEvent(
      new MessageEvent('succeeded', {
        data: JSON.stringify({
          job_id: 'job-a',
          status: 'succeeded',
          progress: 1,
          message: 'Ready',
          at: '2026-11-30T00:00:00Z',
        }),
      }),
    );
    expect(event).toHaveBeenCalledWith(
      expect.objectContaining({ status: 'succeeded' }),
    );
    expect(second.close).toHaveBeenCalledOnce();
    expect(fallback).not.toHaveBeenCalled();
  });
});
