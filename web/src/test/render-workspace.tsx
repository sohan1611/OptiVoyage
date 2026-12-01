import type { FunctionComponent } from 'react';
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  type RouterHistory,
} from '@tanstack/react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderResult } from '@testing-library/react';
import { ThemeProvider } from '@/app/theme-provider';

export function renderWorkspace(
  path: string,
  component: FunctionComponent,
  cache: QueryClient,
  search = '',
): RenderResult & { history: RouterHistory } {
  const root = createRootRoute();
  const route = createRoute({
    getParentRoute: () => root,
    path,
    component,
    validateSearch: (input: Record<string, unknown>) => input,
  });
  const history = createMemoryHistory({ initialEntries: [path + search] });
  const router = createRouter({
    routeTree: root.addChildren([route]),
    history,
  });
  const view = render(
    <QueryClientProvider client={cache}>
      <ThemeProvider>
        <RouterProvider router={router} />
      </ThemeProvider>
    </QueryClientProvider>,
  );
  return { ...view, history };
}
