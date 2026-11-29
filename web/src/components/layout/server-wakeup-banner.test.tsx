import { act, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import { requestWithRecovery } from '@/api/request-transport';
import { ServerWakeupBanner } from './server-wakeup-banner';

const healthResponse = {
  status: 'ok',
  version: '0.1.0',
  engine_version: '0.1.0',
  environment: 'test',
};
afterEach(() => vi.useRealTimers());

describe('server wake-up banner', () => {
  it('appears for a stalled request even after health succeeds, then clears', async () => {
    vi.useFakeTimers();
    vi.spyOn(api, 'health').mockResolvedValue(healthResponse);
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <ServerWakeupBanner />
        <button>Use the console</button>
      </QueryClientProvider>,
    );
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    let answer: ((value: Response) => void) | undefined;
    vi.spyOn(globalThis, 'fetch').mockImplementation(
      () =>
        new Promise((resolve) => {
          answer = resolve;
        }),
    );
    const request = requestWithRecovery(
      new Request('http://localhost/api/v1/meta'),
    );
    await act(() => vi.advanceTimersByTimeAsync(3999));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(screen.getByRole('status')).toHaveTextContent(
      'Waking the demo server (free host, can take up to a minute)',
    );
    expect(screen.getByRole('button')).toBeEnabled();
    await act(async () => {
      answer?.(new Response());
      await request;
    });
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    client.clear();
  });
});
