import { GuidedDemoRoot } from '@/components/guided-demo/guided-demo';
import { calendarSearch } from '@/components/calendar/search';
import { optimizerSearch } from '@/components/optimizer/search';
import { LoadingState } from '@/components/ui/loading-state';
import {
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
  redirect,
  retainSearchParams,
  type RouterHistory,
} from '@tanstack/react-router';
const rootRoute = createRootRoute({
  component: GuidedDemoRoot,
  notFoundComponent: lazyRouteComponent(() => import('@/pages/not-found')),
});
const landingRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: lazyRouteComponent(() => import('@/pages/landing')),
});
const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/app',
  validateSearch: (search: Record<string, unknown>): { plan?: string } => ({
    plan:
      typeof search.plan === 'string' && search.plan.trim()
        ? search.plan
        : undefined,
  }),
  search: { middlewares: [retainSearchParams(['plan'])] },
  component: lazyRouteComponent(() => import('@/components/layout/app-shell')),
});
const appIndex = createRoute({
  getParentRoute: () => appRoute,
  path: '/',
  beforeLoad: ({ search }) =>
    redirect({ to: '/app/command-center', search, replace: true, throw: true }),
});
function searchText(value: unknown) {
  return typeof value === 'string' && value.trim() ? value.trim() : undefined;
}
const commandCenterRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'command-center',
  validateSearch: (
    search: Record<string, unknown>,
  ): { line?: string; deadline?: 'due' | 'upcoming' } => ({
    line: searchText(search.line),
    deadline:
      search.deadline === 'due' || search.deadline === 'upcoming'
        ? search.deadline
        : undefined,
  }),
  component: lazyRouteComponent(() => import('@/pages/command-center')),
});
const opportunitiesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'opportunities',
  component: lazyRouteComponent(() => import('@/pages/opportunities')),
});
const optimizerRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'optimizer',
  validateSearch: optimizerSearch,
  component: lazyRouteComponent(() => import('@/pages/optimizer')),
});
const compareRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'compare',
  validateSearch: (
    search: Record<string, unknown>,
  ): { a?: string; b?: string } => ({
    a: searchText(search.a),
    b: searchText(search.b),
  }),
  component: lazyRouteComponent(() => import('@/pages/compare')),
});
const demandRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'demand',
  component: lazyRouteComponent(() => import('@/pages/demand')),
});
const suppliersRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'suppliers',
  validateSearch: (search: Record<string, unknown>): { supplier?: string } => ({
    supplier: searchText(search.supplier),
  }),
  component: lazyRouteComponent(() => import('@/pages/suppliers')),
});
const modelLabRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'model-lab',
  component: lazyRouteComponent(() => import('@/pages/model-lab')),
});
const riskRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'risk',
  component: lazyRouteComponent(() => import('@/pages/risk')),
});
const pricingRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'pricing',
  validateSearch: (
    search: Record<string, unknown>,
  ): { product?: string; week?: string } => ({
    product: searchText(search.product),
    week: searchText(search.week),
  }),
  component: lazyRouteComponent(() => import('@/pages/pricing')),
});
const liveOpsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'live-ops',
  validateSearch: (search: Record<string, unknown>): { session?: string } => ({
    session:
      typeof search.session === 'string' && search.session
        ? search.session
        : undefined,
  }),
  component: lazyRouteComponent(() => import('@/pages/live-ops')),
});
const ordersRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'orders',
  validateSearch: (search: Record<string, unknown>): { order?: string } => ({
    order: searchText(search.order),
  }),
  component: lazyRouteComponent(() => import('@/pages/orders')),
});
const calendarRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'calendar',
  validateSearch: calendarSearch,
  component: lazyRouteComponent(() => import('@/pages/calendar')),
});
const financialsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'financials',
  component: lazyRouteComponent(() => import('@/pages/financials')),
});
const proofRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'proof',
  component: lazyRouteComponent(() => import('@/pages/proof')),
});
const dataSourcesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'data-sources',
  component: lazyRouteComponent(() => import('@/pages/data-sources')),
});
const settingsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'settings',
  component: lazyRouteComponent(() => import('@/pages/settings')),
});
const usersRoute = createRoute({
  getParentRoute: () => appRoute,
  path: 'users',
  component: lazyRouteComponent(() => import('@/pages/users')),
});
const appNotFoundRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '$',
  component: lazyRouteComponent(() => import('@/pages/not-found')),
});
const routeTree = rootRoute.addChildren([
  landingRoute,
  appRoute.addChildren([
    appIndex,
    commandCenterRoute,
    opportunitiesRoute,
    optimizerRoute,
    compareRoute,
    demandRoute,
    suppliersRoute,
    modelLabRoute,
    riskRoute,
    pricingRoute,
    liveOpsRoute,
    ordersRoute,
    calendarRoute,
    financialsRoute,
    proofRoute,
    dataSourcesRoute,
    settingsRoute,
    usersRoute,
    appNotFoundRoute,
  ]),
]);
export function createAppRouter(history?: RouterHistory) {
  return createRouter({
    routeTree,
    history,
    defaultPreload: 'intent',
    scrollRestoration: true,
    defaultPendingComponent: () => (
      <div className="p-8">
        <LoadingState label="workspace" height={600} />
      </div>
    ),
  });
}
export const router = createAppRouter();
declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}
