import { act, render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RouterProvider, createMemoryHistory } from '@tanstack/react-router';
import { beforeEach, describe, it, expect, vi } from 'vitest';
import { createAppRouter } from './router';
import { Providers } from './providers';
import { api } from '@/api/client';
import { opportunities } from '@/mocks/demand-fixtures';
import { mockPlan } from '@/mocks/fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import { labelPlan, rememberPlan } from '@/lib/plan-library';
import { assistantStorageKey, alertSnoozePrefix } from '@/lib/storage';
import {
  savePlanningPreferences,
  builtInPreferences,
} from '@/lib/planning-preferences';
import { allNavItems } from '@/components/layout/navigation';

const publicNavItems = allNavItems.filter(({ slug }) => slug !== 'users');

async function visit(user: ReturnType<typeof userEvent.setup>, title: string) {
  const nav = within(
    screen.getByRole('navigation', { name: 'Main navigation' }),
  );
  await user.click(nav.getByRole('link', { name: title }));
}
vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
beforeEach(() => {
  window.localStorage.clear();
});
async function openRoute(path = '/app/command-center') {
  const router = createAppRouter(
    createMemoryHistory({ initialEntries: [path] }),
  );
  await router.load();
  const view = render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { ...view, router };
}
describe('console shell', () => {
  it('offers the skip link first in the keyboard order', async () => {
    await openRoute();
    await screen.findByRole('heading', { level: 1, name: 'Command Center' });
    await userEvent.tab();
    const skip = screen.getByRole('link', { name: 'Skip to content' });
    expect(skip).toHaveFocus();
    expect(skip).toHaveAttribute('href', '#main-content');
    expect(document.getElementById('main-content')).toHaveAttribute(
      'tabindex',
      '-1',
    );
  });
  it('opens summary buy-line details and pricing for the selected plan and travel week', async () => {
    const plan = mockPlan({ budget: 25_000_000 });
    plans.set(plan.plan_id, plan);
    const line = [...plan.lines].sort(
      (a, b) => b.expected_profit - a.expected_profit,
    )[0]!;
    const { router } = await openRoute(
      '/app/command-center?plan=' + plan.plan_id,
    );
    const summary = within(
      await screen.findByRole('region', { name: 'What to do next' }),
    );
    await userEvent.click(
      await summary.findByRole('link', {
        name: `${line.product_name} · ${line.travel_week}`,
      }),
    );
    const details = await screen.findByRole('dialog', {
      name: line.product_name,
    });
    expect(details).toHaveTextContent(line.offer_id);
    const supplierHref = within(details)
      .getByRole('link', { name: line.supplier_name })
      .getAttribute('href');
    const supplierUrl = new URL(supplierHref!, window.location.origin);
    expect(supplierUrl.pathname).toBe('/app/suppliers');
    expect(supplierUrl.searchParams.get('supplier')).toBe(line.supplier_id);
    expect(supplierUrl.searchParams.get('plan')).toBe(plan.plan_id);
    expect(router.state.location.search).toMatchObject({
      plan: plan.plan_id,
      line: line.line_id,
    });
    await userEvent.keyboard('{Escape}');
    await waitFor(() =>
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument(),
    );
    await userEvent.click(
      summary.getByRole('link', {
        name: `Pricing & Timing for ${line.product_name}, ${line.travel_week}`,
      }),
    );
    expect(
      await screen.findByRole('combobox', { name: 'Product' }),
    ).toHaveValue(line.product_id);
    expect(screen.getByRole('combobox', { name: 'Travel week' })).toHaveValue(
      line.travel_week,
    );
    expect(router.state.location.search).toMatchObject({
      plan: plan.plan_id,
      product: line.product_id,
      week: line.travel_week,
    });
  });
  it('round-trips the keyboard-selected shortlist through the optimizer URL and clears it', async () => {
    const started = await openRoute('/app/opportunities');
    const table = within(
      await screen.findByRole('table', { name: 'Opportunities' }),
    );
    const [first, second] = table.getAllByRole('checkbox');
    first!.focus();
    await userEvent.keyboard(' ');
    expect(first).toBeChecked();
    await userEvent.click(second!);
    expect(second).toBeChecked();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const ids = opportunities.slice(0, 2).map((item) => item.offer_id!);
    const optimize = screen.getByRole('link', {
      name: 'Optimize with 2 selected',
    });
    await userEvent.click(optimize);
    await screen.findByRole('heading', { name: 'Optimizer Studio' });
    expect(started.router.state.location.search.include_offer_ids).toEqual(ids);
    const href = started.router.state.location.href;
    started.unmount();
    const run = vi.spyOn(api, 'fastPlan');
    const reopened = await openRoute(href);
    const chip = await screen.findByRole('button', {
      name: 'Remove shortlist of 2 offers',
    });
    expect(chip).toHaveTextContent('Shortlist: 2 offers');
    await waitFor(() =>
      expect(run).toHaveBeenCalledWith(
        expect.objectContaining({ include_offer_ids: ids }),
        expect.any(AbortSignal),
      ),
    );
    await waitFor(() => expect(chip).toBeEnabled());
    await userEvent.click(chip);
    await waitFor(() =>
      expect(
        reopened.router.state.location.search.include_offer_ids,
      ).toBeUndefined(),
    );
    await waitFor(() =>
      expect(run).toHaveBeenLastCalledWith(
        expect.objectContaining({ include_offer_ids: null }),
        expect.any(AbortSignal),
      ),
    );
  });
  it('groups pages by lifecycle and shows the current breadcrumb', async () => {
    const user = userEvent.setup();
    await openRoute('/app/risk');
    const desktop = await screen.findByRole('navigation', {
      name: 'Main navigation',
    });
    expect(
      within(desktop).getByRole('link', { name: 'Risk Lab' }),
    ).toHaveAttribute('aria-current', 'page');
    expect(
      screen.getByRole('navigation', { name: 'Breadcrumb' }),
    ).toHaveTextContent(/Workspace\s*\/\s*Risk Lab/);
    const groups = [
      ['Overview', ['Command Center']],
      ['Discover', ['Opportunities', 'Demand Explorer', 'Suppliers']],
      [
        'Plan',
        ['Optimizer Studio', 'Compare plans', 'Pricing & Timing', 'Risk Lab'],
      ],
      [
        'Execute',
        [
          'Live Ops',
          'Procurement orders',
          'Procurement calendar',
          'Plan financials',
        ],
      ],
      ['Evaluate', ['Proof', 'Model Lab']],
      ['Admin', ['Data sources', 'Settings']],
    ] as const;
    const checkGroups = (nav: HTMLElement) => {
      for (const [label, names] of groups) {
        const region = within(within(nav).getByRole('region', { name: label }));
        expect(
          region
            .getAllByRole('link')
            .map((link) => link.getAttribute('aria-label')),
        ).toEqual(names);
      }
    };
    checkGroups(desktop);
    await user.click(screen.getByRole('button', { name: 'Open navigation' }));
    checkGroups(await screen.findByRole('navigation', { name: 'All pages' }));
  });

  it('restores the sidebar collapse preference and opens Account from its footer', async () => {
    const first = await openRoute('/app/risk');
    await userEvent.click(
      screen.getByRole('button', { name: 'Collapse sidebar' }),
    );
    expect(window.localStorage.getItem('optivoyage-sidebar')).toBe('collapsed');
    first.unmount();
    await openRoute('/app/risk');
    await userEvent.click(
      screen.getByRole('button', { name: 'Expand sidebar' }),
    );
    expect(window.localStorage.getItem('optivoyage-sidebar')).toBe('expanded');
    const workspace = screen.getByRole('button', {
      name: 'Procurement workspace, Account / help',
    });
    await userEvent.click(workspace);
    expect(
      await screen.findByRole('menuitem', { name: 'Help & methodology' }),
    ).toBeVisible();
    await userEvent.keyboard('{Escape}');
    expect(workspace).toHaveFocus();
  });

  it('switches pages with Ctrl+K and retains the plan, then opens a recent plan by label', async () => {
    const current = mockPlan({ budget: 25_000_000 });
    const recent = mockPlan({ budget: 50_000_000 });
    plans.set(current.plan_id, current);
    plans.set(recent.plan_id, recent);
    rememberPlan(recent.plan_id);
    labelPlan(recent.plan_id, 'Spring allocation');
    const { router } = await openRoute('/app/risk?plan=' + current.plan_id);
    await userEvent.keyboard('{Control>}k{/Control}');
    const switcher = within(
      await screen.findByRole('dialog', { name: 'Switch page' }),
    );
    const search = switcher.getByRole('combobox', {
      name: 'Search pages and recent plans',
    });
    expect(search).toHaveFocus();
    await userEvent.type(search, 'pricing');
    await userEvent.keyboard('{Enter}');
    expect(
      await screen.findByRole('heading', { name: 'Pricing & Timing' }),
    ).toBeVisible();
    expect(router.state.location.search.plan).toBe(current.plan_id);

    await userEvent.click(
      screen.getByRole('button', { name: 'Search or jump to a page' }),
    );
    const again = within(
      await screen.findByRole('dialog', { name: 'Switch page' }),
    );
    await userEvent.type(again.getByRole('combobox'), 'spring allocation');
    expect(again.getByRole('option', { name: /Recent plans/ })).toBeVisible();
    await userEvent.keyboard('{Enter}');
    await screen.findByRole('heading', { name: 'Command Center', level: 1 });
    expect(router.state.location.search.plan).toBe(recent.plan_id);
  });

  it('opens help from the top bar or Settings and resets scoped storage only after confirmation', async () => {
    savePlanningPreferences({ ...builtInPreferences, budget: 25_000_000 });
    rememberPlan('demo-plan');
    sessionStorage.setItem(
      assistantStorageKey,
      JSON.stringify({
        shareContext: false,
        messages: [{ role: 'user', content: 'Saved question' }],
      }),
    );
    sessionStorage.setItem(alertSnoozePrefix + 'session', 'fixture');
    sessionStorage.setItem('unrelated-session-key', 'keep');
    await openRoute('/app/settings');
    const account = screen.getByRole('button', {
      name: 'Account and appearance',
    });
    await userEvent.click(account);
    await userEvent.click(
      await screen.findByRole('menuitem', { name: 'Help & methodology' }),
    );
    let help = within(
      await screen.findByRole('dialog', { name: 'Help & methodology' }),
    );
    expect(help.getByRole('heading', { name: 'Glossary' })).toBeVisible();
    expect(help.getByRole('link', { name: 'Compare plans' })).toHaveAttribute(
      'href',
      '/app/compare',
    );
    expect(help.getByText(/inventory is simulated/i)).toBeVisible();
    await userEvent.keyboard('{Escape}');
    expect(account).toHaveFocus();

    await userEvent.click(
      within(screen.getByRole('main')).getByRole('button', {
        name: 'Help & methodology',
      }),
    );
    help = within(
      await screen.findByRole('dialog', { name: 'Help & methodology' }),
    );
    const reset = help.getByRole('button', { name: /Reset this browser/ });
    await userEvent.click(reset);
    let confirm = within(
      await screen.findByRole('dialog', { name: /Reset this browser/ }),
    );
    expect(confirm.getByRole('list')).toHaveTextContent(
      'Assistant conversation',
    );
    expect(confirm.getByRole('list')).toHaveTextContent('Alert snoozes');
    await userEvent.click(confirm.getByRole('button', { name: 'Cancel' }));
    expect(sessionStorage.getItem(assistantStorageKey)).toBeTruthy();
    await userEvent.click(reset);
    confirm = within(
      await screen.findByRole('dialog', { name: /Reset this browser/ }),
    );
    await userEvent.click(
      confirm.getByRole('button', { name: 'Reset demo data' }),
    );
    expect(await help.findByText('Browser demo data reset.')).toBeVisible();
    expect(sessionStorage.getItem(assistantStorageKey)).toBeNull();
    expect(sessionStorage.getItem(alertSnoozePrefix + 'session')).toBeNull();
    expect(sessionStorage.getItem('unrelated-session-key')).toBe('keep');
    expect(localStorage.getItem('optivoyage-plan-library')).toBeNull();
    expect(localStorage.getItem('optivoyage-planning-preferences')).toBeNull();
  });

  it('renders all demo nav links and hides account administration', async () => {
    await openRoute();
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Command Center' }),
    ).toBeInTheDocument();
    const nav = within(
      screen.getByRole('navigation', { name: 'Main navigation' }),
    );
    expect(
      nav.queryByRole('link', { name: 'Users & access' }),
    ).not.toBeInTheDocument();
    for (const item of publicNavItems) {
      const link = nav.getByRole('link', { name: item.title });
      expect(
        new URL(link.getAttribute('href')!, window.location.href).pathname,
      ).toBe('/app/' + item.slug);
    }
  });
  it.each(['light', 'dark'])(
    'navigates to every demo page in %s mode using memory history',
    async (theme) => {
      window.localStorage.setItem('optivoyage-theme', theme);
      const user = userEvent.setup();
      await openRoute();
      await screen.findByRole('heading', { level: 1, name: 'Command Center' });
      for (const item of publicNavItems) {
        await visit(user, item.title);
        expect(
          await screen.findByRole('heading', { level: 1, name: item.title }),
        ).toBeInTheDocument();
        await waitFor(() =>
          expect(document.title).toBe(item.title + ' \u00b7 OptiVoyage'),
        );
        expect(
          document.head.querySelectorAll('meta[name="description"]'),
        ).toHaveLength(1);
        expect(
          document.head.querySelector('meta[name="description"]'),
        ).toHaveAttribute('content', expect.stringMatching(/\S/));
        expect(
          within(
            screen.getByRole('navigation', { name: 'Breadcrumb' }),
          ).getByText(item.title),
        ).toHaveAttribute('aria-current', 'page');
      }
    },
  );
  it('preserves deep-linked plan selection across navigation and browser history', async () => {
    const old = mockPlan({ budget: 25_000_000 });
    const next = mockPlan({ budget: 50_000_000 });
    plans.set(old.plan_id, old);
    plans.set(next.plan_id, next);
    const { router } = await openRoute(
      '/app/command-center?plan=' + old.plan_id,
    );
    await screen.findByRole('table', { name: 'Buy plan' });
    expect(
      screen.getByRole('textbox', { name: 'Maximum buy budget' }),
    ).toHaveValue('₹2,50,00,000.00');

    await act(async () =>
      router.navigate({
        to: '/app/command-center',
        search: { plan: next.plan_id },
      }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole('textbox', { name: 'Maximum buy budget' }),
      ).toHaveValue('₹5,00,00,000.00'),
    );
    await visit(userEvent.setup(), 'Pricing & Timing');
    expect(await screen.findByRole('combobox', { name: 'Plan' })).toHaveValue(
      next.plan_id,
    );
    expect(router.state.location.search.plan).toBe(next.plan_id);

    act(() => router.history.back());
    await screen.findByRole('table', { name: 'Buy plan' });
    act(() => router.history.back());
    await waitFor(() =>
      expect(
        screen.getByRole('textbox', { name: 'Maximum buy budget' }),
      ).toHaveValue('₹2,50,00,000.00'),
    );
    act(() => router.history.forward());
    await waitFor(() =>
      expect(
        screen.getByRole('textbox', { name: 'Maximum buy budget' }),
      ).toHaveValue('₹5,00,00,000.00'),
    );
  });

  it('opens dataset provenance from the shell', async () => {
    await openRoute('/app/settings');
    await userEvent.click(
      await screen.findByRole('button', {
        name: 'Simulated market',
      }),
    );
    const panel = screen.getByRole('dialog', { name: 'Dataset provenance' });
    expect(panel).toHaveTextContent('Synthetic market twin');
    expect(panel).toHaveTextContent('Engine version');
    expect(panel).toHaveTextContent('Open offers');
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('redirects the app index', async () => {
    const { router } = await openRoute('/app');
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Command Center' }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/app/command-center');
  });
  it('switches theme and opens help and the page switcher from the account menu', async () => {
    const user = userEvent.setup();
    await openRoute();
    await screen.findByRole('heading', { level: 1, name: 'Command Center' });
    const account = screen.getByRole('button', {
      name: 'Account and appearance',
    });
    await user.click(account);
    await user.click(
      await screen.findByRole('menuitemradio', { name: 'Dark' }),
    );
    expect(window.localStorage.getItem('optivoyage-theme')).toBe('dark');
    await user.click(account);
    await user.click(
      await screen.findByRole('menuitem', { name: /Help & methodology/ }),
    );
    expect(
      await screen.findByRole('dialog', { name: 'Help & methodology' }),
    ).toBeVisible();
    await user.keyboard('{Escape}');
    await user.click(account);
    await user.click(
      await screen.findByRole('menuitem', { name: /Switch page/ }),
    );
    expect(
      await screen.findByRole('dialog', { name: 'Switch page' }),
    ).toBeVisible();
  });
  it('opens mobile navigation, closes it after choosing a route, and returns focus', async () => {
    const user = userEvent.setup();
    await openRoute();
    await screen.findByRole('heading', { level: 1, name: 'Command Center' });
    await user.click(screen.getByRole('button', { name: 'Open navigation' }));
    const dialog = await screen.findByRole('dialog', {
      name: 'Console navigation',
    });
    await user.click(within(dialog).getByRole('link', { name: 'Risk Lab' }));
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Risk Lab' }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument(),
    );
  });
  it('renders a styled unknown-route fallback', async () => {
    await openRoute('/app/unknown');
    expect(
      await screen.findByRole('heading', { name: 'Uncharted territory.' }),
    ).toBeInTheDocument();
    expect(document.title).toBe('Page not found \u00b7 OptiVoyage');
    expect(
      screen.getByRole('navigation', { name: 'Main navigation' }),
    ).toBeInTheDocument();
  });
  it('renders the landing CTA', async () => {
    await openRoute('/');
    await waitFor(() =>
      expect(document.title).toBe(
        'Inventory decisions, with conviction \u00b7 OptiVoyage',
      ),
    );
    const consoleLinks = await screen.findAllByRole('link', {
      name: 'Open workspace',
    });
    expect(consoleLinks).toHaveLength(3);
    for (const link of consoleLinks) {
      expect(link).toHaveAttribute('href', '/app/command-center');
    }
  });
});
