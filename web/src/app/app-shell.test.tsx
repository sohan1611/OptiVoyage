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
import { allNavItems } from '@/components/layout/navigation';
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
    expect(
      await screen.findByRole('dialog', { name: line.product_name }),
    ).toHaveTextContent(line.offer_id);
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
  it('renders every nav link', async () => {
    await openRoute();
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Command Center' }),
    ).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Main navigation' });
    for (const item of allNavItems) {
      const container =
        item.slug === 'settings'
          ? screen.getByRole('complementary', { name: 'Desktop sidebar' })
          : nav;
      const link = within(container).getByRole('link', { name: item.title });
      expect(
        new URL(link.getAttribute('href')!, window.location.href).pathname,
      ).toBe('/app/' + item.slug);
    }
  });
  it.each(['light', 'dark'])(
    'navigates to every page in %s mode using memory history',
    async (theme) => {
      window.localStorage.setItem('optivoyage-theme', theme);
      const user = userEvent.setup();
      await openRoute();
      await screen.findByRole('heading', { level: 1, name: 'Command Center' });
      for (const item of allNavItems) {
        await user.click(screen.getByRole('link', { name: item.title }));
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
        expect(screen.getByRole('link', { name: item.title })).toHaveAttribute(
          'aria-current',
          'page',
        );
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
    await userEvent.click(
      screen.getByRole('link', { name: 'Pricing & Timing' }),
    );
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
        name: 'Simulated data · small · as of 20 Nov 2026',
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
  it('collapses the sidebar and safely persists it', async () => {
    await openRoute();
    await screen.findByRole('heading', { level: 1, name: 'Command Center' });
    await userEvent.click(
      screen.getByRole('button', { name: 'Collapse sidebar' }),
    );
    expect(window.localStorage.getItem('optivoyage-sidebar')).toBe('collapsed');
    expect(
      screen.getByRole('link', { name: 'Optimizer Studio' }),
    ).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'Expand sidebar' }),
    );
    expect(window.localStorage.getItem('optivoyage-sidebar')).toBe('expanded');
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
      name: 'Open the console',
    });
    expect(consoleLinks).toHaveLength(3);
    for (const link of consoleLinks) {
      expect(link).toHaveAttribute('href', '/app/command-center');
    }
  });
});
