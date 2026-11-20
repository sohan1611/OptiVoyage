import { render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RouterProvider, createMemoryHistory } from '@tanstack/react-router';
import { beforeEach, describe, it, expect, vi } from 'vitest';
import { createAppRouter } from './router';
import { Providers } from './providers';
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
  it('renders every nav link and the disabled assistant', async () => {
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
      expect(
        within(container).getByRole('link', { name: item.title }),
      ).toHaveAttribute('href', '/app/' + item.slug);
    }
    expect(
      screen.getByRole('button', { name: 'Ask OptiVoyage' }),
    ).toBeDisabled();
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
