import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { useWorldMap } from './map-hooks';

const mocks = vi.hoisted(() => ({ registerMap: vi.fn() }));
vi.mock('@/assets/world-map', () => ({
  worldCountries: '{"type":"FeatureCollection","features":[]}',
}));
vi.mock('@/components/charts/map-runtime', () => ({
  registerMap: mocks.registerMap,
}));

describe('lazy world map', () => {
  it('waits until the map is needed and registers local boundaries once per cache', async () => {
    const cache = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={cache}>{children}</QueryClientProvider>
    );
    const { result, rerender } = renderHook(
      ({ enabled }) => useWorldMap(enabled),
      { initialProps: { enabled: false }, wrapper },
    );
    expect(result.current.fetchStatus).toBe('idle');
    expect(mocks.registerMap).not.toHaveBeenCalled();
    rerender({ enabled: true });
    await waitFor(() => expect(result.current.data).toBe(true));
    expect(mocks.registerMap).toHaveBeenCalledWith(
      'world-110m',
      expect.stringContaining('FeatureCollection'),
    );
    rerender({ enabled: false });
    rerender({ enabled: true });
    expect(mocks.registerMap).toHaveBeenCalledOnce();
  });
});
