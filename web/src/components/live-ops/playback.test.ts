import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { usePlayback } from './playback';

afterEach(() => vi.useRealTimers());
describe('simulation playback', () => {
  it('advances every 1.5 seconds, pauses, waits for requests and stops at the end', async () => {
    vi.useFakeTimers();
    const advance = vi.fn();
    const { result, rerender, unmount } = renderHook(
      ({ busy, finished }) => usePlayback(advance, busy, finished),
      { initialProps: { busy: false, finished: false } },
    );
    act(() => result.current.toggle());
    await act(() => vi.advanceTimersByTimeAsync(1499));
    expect(advance).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(advance).toHaveBeenCalledTimes(1);
    rerender({ busy: true, finished: false });
    await act(() => vi.advanceTimersByTimeAsync(4500));
    expect(advance).toHaveBeenCalledTimes(1);
    rerender({ busy: false, finished: false });
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(advance).toHaveBeenCalledTimes(2);
    act(() => result.current.pause());
    await act(() => vi.advanceTimersByTimeAsync(4500));
    expect(advance).toHaveBeenCalledTimes(2);
    act(() => result.current.toggle());
    rerender({ busy: false, finished: true });
    await act(() => vi.advanceTimersByTimeAsync(4500));
    expect(result.current.playing).toBe(false);
    expect(advance).toHaveBeenCalledTimes(2);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
  it('disables playback for reduced motion and reacts to preference changes', async () => {
    vi.useFakeTimers();
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    let listener: ((event: MediaQueryListEvent) => void) | undefined;
    vi.spyOn(window, 'matchMedia').mockReturnValue({
      ...media,
      matches: true,
      addEventListener: vi.fn(
        (_type, callback: EventListenerOrEventListenerObject) => {
          listener = callback as (event: MediaQueryListEvent) => void;
        },
      ),
    });
    const advance = vi.fn();
    const { result } = renderHook(() => usePlayback(advance, false, false));
    act(() => result.current.toggle());
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(result.current.reduced).toBe(true);
    expect(result.current.playing).toBe(false);
    expect(advance).not.toHaveBeenCalled();
    act(() => listener?.({ matches: false } as MediaQueryListEvent));
    act(() => result.current.pause());
    act(() => result.current.toggle());
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(advance).toHaveBeenCalledTimes(1);
    act(() => listener?.({ matches: true } as MediaQueryListEvent));
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(advance).toHaveBeenCalledTimes(1);
    expect(result.current.playing).toBe(false);
  });
});
