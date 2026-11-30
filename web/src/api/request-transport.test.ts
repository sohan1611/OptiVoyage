import { afterEach, describe, expect, it, vi } from 'vitest';
import { demoRoleHeader, setDemoRole } from './identity';
import { hasSlowRequests, requestWithRecovery } from './request-transport';

const url = 'http://localhost/api/v1/meta';

afterEach(() => vi.useRealTimers());

describe('request recovery', () => {
  it('keeps multipart data and attaches the active demo role', async () => {
    setDemoRole('admin');
    const form = new FormData();
    form.append('plan', 'fixture mapping');
    const fetch = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(Response.json({}));
    await requestWithRecovery(new Request(url, { method: 'POST', body: form }));
    const request = fetch.mock.calls[0]?.[0];
    expect(request).toBeInstanceOf(Request);
    if (!(request instanceof Request))
      throw new Error('Expected a multipart Request.');
    expect(request.headers.get(demoRoleHeader)).toBe('admin');
    expect(request.headers.get('content-type')).toContain(
      'multipart/form-data; boundary=',
    );
    expect((await request.formData()).get('plan')).toBe('fixture mapping');
  });

  it('backs off after network errors and gateway failures and stops after four attempts', async () => {
    vi.useFakeTimers();
    const fetch = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new TypeError('Network unavailable'))
      .mockResolvedValueOnce(new Response(null, { status: 502 }))
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(new Response(null, { status: 504 }));
    const response = requestWithRecovery(new Request(url));
    await vi.advanceTimersByTimeAsync(499);
    expect(fetch).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(3001);
    expect((await response).status).toBe(504);
    expect(fetch).toHaveBeenCalledTimes(4);
  });

  it('preserves an actionable 503 and sends a write only once', async () => {
    const unavailable = Response.json(
      { detail: 'Choose the default inputs.' },
      {
        status: 503,
        headers: { 'Content-Type': 'application/problem+json' },
      },
    );
    const fetch = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(unavailable)
      .mockResolvedValueOnce(new Response(null, { status: 502 }));
    const response = await requestWithRecovery(new Request(url));
    expect(await response.json()).toEqual({
      detail: 'Choose the default inputs.',
    });
    expect(fetch).toHaveBeenCalledTimes(1);
    await requestWithRecovery(new Request(url, { method: 'POST', body: '{}' }));
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('marks a request slow at four seconds and aborts it at the deadline', async () => {
    vi.useFakeTimers();
    vi.spyOn(globalThis, 'fetch').mockImplementation(
      (input) =>
        new Promise((_, reject) => {
          if (!(input instanceof Request))
            throw new Error('Expected a request');
          input.signal.addEventListener(
            'abort',
            () => reject(new DOMException('Aborted', 'AbortError')),
            { once: true },
          );
        }),
    );
    const response = requestWithRecovery(new Request(url));
    const rejected = expect(response).rejects.toThrow('took too long');
    await vi.advanceTimersByTimeAsync(3999);
    expect(hasSlowRequests()).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(hasSlowRequests()).toBe(true);
    await vi.advanceTimersByTimeAsync(61_000);
    await rejected;
    expect(hasSlowRequests()).toBe(false);
  });
});
