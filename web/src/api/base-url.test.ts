import { afterEach, describe, expect, it, vi } from 'vitest';

const accepted = {
  job_id: 'a-job',
  events_url: '/api/v1/jobs/a-job/events',
  status_url: '/api/v1/jobs/a-job',
};

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.resetModules();
});

describe('API deployment base URL', () => {
  it.each([undefined, '', '/api/v1/'])(
    'keeps same-origin defaults for %s',
    async (value) => {
      vi.stubEnv('VITE_API_BASE_URL', value);
      vi.resetModules();
      const { API_BASE_URL, apiEventUrl } = await import('./base-url');
      expect(API_BASE_URL).toBe('/api/v1');
      expect(apiEventUrl(accepted.events_url)).toBe(accepted.events_url);
    },
  );

  it('uses the configured root for fetch and credential-free EventSource', async () => {
    vi.stubEnv('VITE_API_BASE_URL', ' https://api.example.com/custom/api/v1/ ');
    vi.resetModules();
    const fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({}), {
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    vi.stubGlobal('fetch', fetch);
    const events = vi.fn();
    class Source {
      constructor(url: string, options?: EventSourceInit) {
        events(url, options);
      }
      addEventListener = vi.fn();
      close = vi.fn();
      onerror = null;
    }
    vi.stubGlobal('EventSource', Source);
    const { api } = await import('./client');
    const { subscribeJob } = await import('./job-events');
    const { apiEventUrl } = await import('./base-url');
    await api.meta();
    expect((fetch.mock.calls[0]![0] as Request).url).toBe(
      'https://api.example.com/custom/api/v1/meta',
    );
    const close = subscribeJob(accepted, vi.fn(), vi.fn());
    expect(events).toHaveBeenCalledWith(
      'https://api.example.com/custom/api/v1/jobs/a-job/events',
      { withCredentials: false },
    );
    expect(apiEventUrl(`${accepted.events_url}?after=1`)).toBe(
      'https://api.example.com/custom/api/v1/jobs/a-job/events?after=1',
    );
    close();
  });
});
