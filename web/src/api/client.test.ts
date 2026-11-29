import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '@/mocks/node';
import { api } from './client';

const accepted = {
  job_id: 'job-1',
  status: 'queued' as const,
  events_url: '/api/v1/jobs/job-1/events',
};

describe('job submission idempotency', () => {
  it('sends the key and reports whether the server attached to an existing job', async () => {
    const keys: (string | null)[] = [];
    let status = 202;
    server.use(
      http.post('*/api/v1/plans', ({ request }) => {
        keys.push(request.headers.get('Idempotency-Key'));
        return HttpResponse.json(accepted, { status });
      }),
    );
    const fresh = await api.exactPlan({ budget: 50_000_000 }, 'key-1');
    expect(fresh).toMatchObject({ job_id: 'job-1', attached: false });
    status = 200;
    const replay = await api.exactPlan({ budget: 50_000_000 }, 'key-1');
    expect(replay).toMatchObject({ job_id: 'job-1', attached: true });
    expect(keys).toEqual(['key-1', 'key-1']);
  });
});
