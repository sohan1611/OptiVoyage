import { demoRoleKey, useIdentity } from '@/api/identity';
import { server } from '@/mocks/node';
import {
  builtInPreferences,
  savePlanningPreferences,
} from '@/lib/planning-preferences';
import { resetPlans } from '@/mocks/handlers';
import { planLibraryKey, usePlanLibrary } from '@/lib/plan-library';
import { usePlanningStore } from '@/api/planning-store';
import '@testing-library/jest-dom/vitest';
import { afterAll, afterEach, beforeAll, beforeEach, vi } from 'vitest';
import { cleanup, configure } from '@testing-library/react';
// GitHub's 2-core runners need longer than the 1 s default for findBy/waitFor.
const runtime = globalThis as {
  process?: { env?: Record<string, string | undefined> };
};
if (runtime.process?.env?.GITHUB_ACTIONS)
  configure({ asyncUtilTimeout: 10_000 });
afterEach(() => {
  cleanup();
  document.documentElement.classList.remove('dark');
});
Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: vi.fn((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});
class ResizeObserverMock {
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
}
vi.stubGlobal('ResizeObserver', ResizeObserverMock);
window.scrollTo = vi.fn();
Element.prototype.scrollTo = vi.fn();
Element.prototype.scrollIntoView = vi.fn();

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
beforeEach(() => {
  window.sessionStorage.clear();
  window.localStorage.removeItem(demoRoleKey);
  useIdentity.setState(useIdentity.getInitialState(), true);
  window.localStorage.removeItem(planLibraryKey);
  usePlanLibrary.setState({ entries: [] });
  savePlanningPreferences(builtInPreferences);
  usePlanningStore.setState({ budget: null, draft: null });
});
afterEach(() => {
  server.resetHandlers();
  resetPlans();
});
afterAll(() => server.close());
