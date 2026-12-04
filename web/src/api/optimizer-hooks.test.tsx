import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/mocks/node';
import { mockPlan } from '@/mocks/fixtures';
import { getMockJob } from '@/mocks/optimizer-fixtures';
import { api } from './client';
import { demoRoleHeader, setDemoRole } from './identity';
import { toPlanRequest } from './requests';
import { useFastPlan, useJob } from './optimizer-hooks';
import type { JobEvent, PlanInput, PlanRequest } from './types';

function setup() {
  const cache = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return {
    cache,
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={cache}>{children}</QueryClientProvider>
    ),
  };
}
class TestEventSource extends EventTarget {
  static instances: TestEventSource[] = [];
  onerror: (() => void) | null = null;
  close = vi.fn();
  constructor(readonly url: string) {
    super();
    TestEventSource.instances.push(this);
  }
  emit(event: JobEvent, name = 'progress') {
    this.dispatchEvent(new MessageEvent(name, { data: JSON.stringify(event) }));
  }
}
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  TestEventSource.instances = [];
});

describe('optimizer jobs', () => {
  it('polls with identity headers when native job events cannot carry the selected role', async () => {
    vi.stubGlobal('EventSource', TestEventSource);
    const accepted = await api.exactPlan({ budget: 50_000_000 });
    setDemoRole('analyst');
    const seen: (string | null)[] = [];
    server.use(
      http.get('*/api/v1/jobs/:job_id', ({ request }) => {
        seen.push(request.headers.get(demoRoleHeader));
        return HttpResponse.json(getMockJob(accepted.job_id));
      }),
    );
    const { result } = renderHook(() => useJob(accepted), setup());
    await waitFor(() =>
      expect(result.current.data?.job_id).toBe(accepted.job_id),
    );
    expect(result.current.polling).toBe(true);
    expect(seen).toEqual(['analyst']);
    expect(TestEventSource.instances).toHaveLength(0);
  });

  it('updates progress from named events and fetches the result reference on completion', async () => {
    vi.stubGlobal('EventSource', TestEventSource);
    const accepted = await api.exactPlan({ budget: 50_000_000 });
    const job = { ...getMockJob(accepted.job_id)! };
    server.use(http.get('*/api/v1/jobs/:job_id', () => HttpResponse.json(job)));
    const { result, unmount } = renderHook(() => useJob(accepted), setup());
    await waitFor(() => expect(result.current.data?.status).toBe('queued'));
    const source = TestEventSource.instances[0]!;
    expect(source.url).toBe(accepted.events_url);
    act(() =>
      source.emit({
        job_id: accepted.job_id,
        status: 'running',
        progress: 0.6,
        message: 'Solving portfolio',
        at: new Date().toISOString(),
        error: null,
      }),
    );
    expect(result.current.progress).toMatchObject({
      status: 'running',
      progress: 0.6,
      message: 'Solving portfolio',
    });
    act(() =>
      source.emit({
        job_id: accepted.job_id,
        status: 'running',
        progress: 0.2,
        message: 'Earlier update',
        at: new Date().toISOString(),
        error: null,
      }),
    );
    expect(result.current.progress?.progress).toBe(0.6);
    Object.assign(job, {
      status: 'succeeded',
      progress: 1,
      result_type: 'plan',
      result_id: 'completed-plan',
    });
    act(() =>
      source.emit(
        {
          job_id: accepted.job_id,
          status: 'succeeded',
          progress: 1,
          message: 'Completed',
          at: new Date().toISOString(),
          error: null,
        },
        'succeeded',
      ),
    );
    await waitFor(() =>
      expect(result.current.data?.result_id).toBe('completed-plan'),
    );
    expect(result.current.isRunning).toBe(false);
    expect(source.close).toHaveBeenCalled();
    unmount();
  });
  it('polls every second after SSE reconnect attempts fail', async () => {
    vi.stubGlobal('EventSource', TestEventSource);
    const accepted = await api.exactPlan({ budget: 50_000_000 });
    let calls = 0;
    server.use(
      http.get('*/api/v1/jobs/:job_id', () => {
        calls++;
        return HttpResponse.json(getMockJob(accepted.job_id));
      }),
    );
    const { result } = renderHook(() => useJob(accepted), setup());
    await waitFor(() => expect(result.current.data?.status).toBe('queued'));
    expect(calls).toBe(1);
    act(() => TestEventSource.instances[0]!.onerror?.());
    expect(result.current.polling).toBe(false);
    await waitFor(() => expect(TestEventSource.instances).toHaveLength(2));
    act(() => TestEventSource.instances[1]!.onerror?.());
    await waitFor(() => expect(TestEventSource.instances).toHaveLength(3), {
      timeout: 1500,
    });
    act(() => TestEventSource.instances[2]!.onerror?.());
    expect(result.current.polling).toBe(true);
    // The fallback refetches at once, then keeps polling every second.
    await waitFor(
      () => {
        expect(calls).toBeGreaterThanOrEqual(2);
        expect(result.current.progress?.status).toBe('running');
      },
      { timeout: 1800 },
    );
    expect(TestEventSource.instances[0]!.close).toHaveBeenCalled();
  });
  it('falls back for malformed events and supports cancellation through DELETE', async () => {
    vi.stubGlobal('EventSource', TestEventSource);
    const accepted = await api.exactPlan({ budget: 50_000_000 });
    const { result } = renderHook(() => useJob(accepted), setup());
    await waitFor(() => expect(result.current.data?.status).toBe('queued'));
    act(() => {
      TestEventSource.instances[0]!.dispatchEvent(
        new MessageEvent('progress', { data: 'not JSON' }),
      );
    });
    expect(result.current.polling).toBe(true);
    await act(async () => {
      await result.current.cancel.mutateAsync();
    });
    await waitFor(() => expect(result.current.data?.status).toBe('canceled'));
    expect(result.current.isRunning).toBe(false);
    expect((await api.job(accepted.job_id)).result_id).toBeNull();
    await expect(api.cancelJob(accepted.job_id)).rejects.toMatchObject({
      status: 409,
    });
  });
  it('does not request an absent job and closes old streams when the job changes', async () => {
    vi.stubGlobal('EventSource', TestEventSource);
    const context = setup();
    const idle = renderHook(() => useJob(undefined), context);
    expect(idle.result.current.fetchStatus).toBe('idle');
    const first = await api.exactPlan({ budget: 50_000_000 });
    const second = await api.exactPlan({ budget: 25_000_000 });
    const tracker = renderHook(({ accepted }) => useJob(accepted), {
      ...context,
      initialProps: { accepted: first },
    });
    await waitFor(() =>
      expect(tracker.result.current.data?.job_id).toBe(first.job_id),
    );
    const source = TestEventSource.instances[0]!;
    tracker.rerender({ accepted: second });
    await waitFor(() =>
      expect(tracker.result.current.data?.job_id).toBe(second.job_id),
    );
    expect(source.close).toHaveBeenCalled();
    expect(tracker.result.current.progress?.job_id).toBe(second.job_id);
  });
});

describe('fast planning debounce', () => {
  it('posts once per settled change and retains the prior plan during the next debounce', async () => {
    vi.useFakeTimers();
    const requests: PlanRequest[] = [];
    vi.spyOn(api, 'fastPlan').mockImplementation((body) => {
      requests.push(toPlanRequest(body));
      return Promise.resolve(mockPlan(body));
    });
    const context = setup();
    const initialInput: PlanInput = { budget: 50_000_000 };
    const { result, rerender } = renderHook(
      ({ input }: { input: PlanInput }) => useFastPlan(input),
      {
        ...context,
        initialProps: { input: initialInput },
      },
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(249);
    });
    expect(requests).toHaveLength(0);
    rerender({ input: { budget: 25_000_000, risk_aversion: 0.7 } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });
    rerender({
      input: { budget: 30_000_000, risk_aversion: 0.8, kinds: ['hotel_room'] },
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(249);
    });
    expect(requests).toHaveLength(0);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(requests).toHaveLength(1);
    expect(requests[0]).toMatchObject({
      budget: 30_000_000,
      risk_aversion: 0.8,
      kinds: ['hotel_room'],
      mode: 'fast',
    });
    expect(result.current.data?.request.budget).toBe(30_000_000);
    rerender({ input: { budget: 40_000_000 } });
    expect(result.current.data?.request.budget).toBe(30_000_000);
    expect(result.current.isUpdating).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(255);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(requests).toHaveLength(2);
    expect(result.current.data?.request.budget).toBe(40_000_000);
  });
});
