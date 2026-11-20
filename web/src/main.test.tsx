import { waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  render: vi.fn(),
  start: vi.fn<() => Promise<void>>(),
}));
vi.mock('react-dom/client', () => ({
  default: { createRoot: () => ({ render: mocks.render }) },
}));
vi.mock('@/mocks/browser', () => ({ worker: { start: mocks.start } }));

afterEach(() => {
  vi.unstubAllEnvs();
});
describe('API mock startup flag', () => {
  it.each([
    [true, undefined, true],
    [true, 'false', false],
    [false, 'true', false],
  ] as const)(
    'starts mocks only in development when enabled (DEV=%s, flag=%s)',
    async (development, flag, expected) => {
      vi.resetModules();
      mocks.render.mockClear();
      mocks.start.mockReset();
      mocks.start.mockResolvedValue(undefined);
      vi.stubEnv('DEV', development);
      vi.stubEnv('VITE_API_MOCKS', flag);
      const root = document.createElement('div');
      root.id = 'root';
      document.body.append(root);
      await import('./main');
      await waitFor(() => expect(mocks.render).toHaveBeenCalledOnce());
      expect(mocks.start).toHaveBeenCalledTimes(expected ? 1 : 0);
      if (expected)
        expect(mocks.start.mock.invocationCallOrder[0]).toBeLessThan(
          mocks.render.mock.invocationCallOrder[0]!,
        );
      root.remove();
    },
  );
});
