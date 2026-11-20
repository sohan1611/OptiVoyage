import { describe, expect, it, vi } from 'vitest';
import { api, client } from '@/api/client';
import { mockJobStream } from './optimizer-fixtures';
import { mockPlan } from './fixtures';

describe('optimization mock contract', () => {
  it('cleans up a stream when the consumer cancels or the request aborts', async () => {
    const accepted = await api.exactPlan({ budget: 50_000_000 });
    const abort = new AbortController();
    const cancelled = mockJobStream(accepted.job_id, abort.signal).getReader();
    await cancelled.read();
    await expect(cancelled.cancel()).resolves.toBeUndefined();
    const disconnected = mockJobStream(
      accepted.job_id,
      abort.signal,
    ).getReader();
    await disconnected.read();
    abort.abort();
    expect((await disconnected.read()).done).toBe(true);
  });
  it('streams named stages, resolves an exact result, and closes after completion', async () => {
    let now = Date.now();
    vi.spyOn(Date, 'now').mockImplementation(() => now);
    const accepted = await api.exactPlan({ budget: 50_000_000 });
    const queued = await api.job(accepted.job_id);
    expect(queued).toMatchObject({
      status: 'queued',
      progress: 0,
      result_type: null,
      result_id: null,
    });
    const stream = await client.GET('/jobs/{job_id}/events', {
      params: { path: { job_id: accepted.job_id } },
      parseAs: 'stream',
    });
    expect(stream.response.headers.get('content-type')).toContain(
      'text/event-stream',
    );
    const reader = stream.data!.getReader();
    const decoder = new TextDecoder();
    let text = decoder.decode((await reader.read()).value);
    const start = now;
    for (const offset of [400, 1400, 2800, 4000]) {
      now = start + offset;
      text += decoder.decode((await reader.read()).value);
    }
    expect((await reader.read()).done).toBe(true);
    for (const message of [
      'Building scenarios',
      'Solving portfolio',
      'Evaluating 10,000 scenarios',
    ])
      expect(text).toContain(message);
    expect(text).toContain('event: progress\ndata:');
    expect(text).toContain('event: succeeded\ndata:');
    const completed = await api.job(accepted.job_id);
    expect(completed).toMatchObject({
      status: 'succeeded',
      progress: 1,
      result_type: 'plan',
    });
    const exact = await api.plan(completed.result_id!);
    const fast = await api.fastPlan({ budget: 50_000_000 });
    expect(exact.metrics.expected_profit).toBeLessThan(
      fast.metrics.expected_profit,
    );
    expect(exact.metrics.cvar_95).toBeLessThan(
      mockPlan({ budget: 50_000_000, mode: 'exact', risk_aversion: 0 }).metrics
        .cvar_95!,
    );
    expect(exact.metrics.var_95).toBeTypeOf('number');
    expect(exact.metrics.prob_loss).toBeGreaterThan(0);
    expect(fast.metrics.cvar_95).toBeNull();
    for (const slices of Object.values(exact.allocation))
      expect(
        slices.reduce((sum, slice) => sum + slice.expected_profit, 0),
      ).toBeCloseTo(exact.metrics.expected_profit);
  });
  it('returns six frontier points, a knee and retrievable plans for the same constraints', async () => {
    let now = Date.now();
    vi.spyOn(Date, 'now').mockImplementation(() => now);
    const accepted = await api.createFrontier({
      budget: 25_000_000,
      kinds: ['hotel_room'],
    });
    expect((await api.job(accepted.job_id)).kind).toBe('frontier');
    now += 4000;
    const completed = await api.job(accepted.job_id);
    expect(completed.result_type).toBe('frontier');
    const frontier = await api.frontier(completed.result_id!);
    expect(frontier.points).toHaveLength(6);
    expect(frontier.knee_index).toBe(3);
    for (const point of frontier.points) {
      const plan = await api.plan(point.plan_id);
      expect(plan.request).toMatchObject({
        budget: 25_000_000,
        kinds: ['hotel_room'],
        risk_aversion: point.risk_aversion,
      });
      expect(point.expected_profit).toBe(plan.metrics.expected_profit);
    }
    expect(frontier.points.at(-1)!.cvar_95).toBeLessThan(
      frontier.points[0]!.cvar_95,
    );
    await expect(api.job('missing')).rejects.toMatchObject({ status: 404 });
    await expect(api.frontier('missing')).rejects.toMatchObject({
      status: 404,
    });
    await expect(
      api.createFrontier({ budget: 100, risk_aversions: [] }),
    ).rejects.toMatchObject({ status: 422 });
  });
});
