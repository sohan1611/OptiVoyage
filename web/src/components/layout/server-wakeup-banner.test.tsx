import { act, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import { ServerWakeupBanner } from './server-wakeup-banner';

const response = {
  status: 'ok',
  version: '0.1.0',
  engine_version: '0.1.0',
  environment: 'test',
};
afterEach(() => vi.useRealTimers());

function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={client}>
      <ServerWakeupBanner />
      <button>Use the console</button>
    </QueryClientProvider>,
  );
  return { ...view, client };
}

describe('server wake-up banner', () => {
  it('appears after three seconds without blocking controls, then clears on health success', async () => {
    vi.useFakeTimers();
    let answer: ((value: typeof response) => void) | undefined;
    vi.spyOn(api, 'health').mockImplementation(
      () =>
        new Promise((resolve) => {
          answer = resolve;
        }),
    );
    const { client } = setup();
    await act(() => vi.advanceTimersByTimeAsync(2_999));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(screen.getByRole('status')).toHaveTextContent(
      'Starting the demo server, this can take about a minute on free hosting',
    );
    expect(screen.getByRole('button')).toBeEnabled();
    await act(async () => {
      answer?.(response);
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    client.clear();
  });

  it('never flashes for a fast health response and reuses the first successful result', async () => {
    vi.useFakeTimers();
    const health = vi.spyOn(api, 'health').mockResolvedValue(response);
    const { client, rerender } = setup();
    await act(() => vi.advanceTimersByTimeAsync(4_000));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    rerender(
      <QueryClientProvider client={client}>
        <ServerWakeupBanner />
      </QueryClientProvider>,
    );
    await act(() => vi.advanceTimersByTimeAsync(4_000));
    expect(health).toHaveBeenCalledTimes(1);
    client.clear();
  });
});
