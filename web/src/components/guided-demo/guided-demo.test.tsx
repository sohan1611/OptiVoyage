import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Providers } from '@/app/providers';
import { createAppRouter } from '@/app/router';
import { mockPlan } from '@/mocks/fixtures';
import { server } from '@/mocks/node';
import { plans } from '@/mocks/optimizer-fixtures';
import { guidedDemoStorageKey } from './context';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));

async function openRoute(initial: string) {
  const router = createAppRouter(
    createMemoryHistory({ initialEntries: [initial] }),
  );
  await router.load();
  return {
    ...render(
      <Providers>
        <RouterProvider router={router} />
      </Providers>,
    ),
    router,
  };
}

async function startTour(user: ReturnType<typeof userEvent.setup>) {
  await user.click(
    await screen.findByRole('button', { name: 'Try guided demo' }),
  );
  return within(
    await screen.findByRole('dialog', { name: 'Welcome to OptiVoyage' }),
  );
}

beforeEach(() => {
  localStorage.removeItem(guidedDemoStorageKey);
});
afterEach(() => {
  vi.unstubAllEnvs();
});

describe('guided demo', () => {
  it('steps through workspace routes and keeps the selected plan when moving back', async () => {
    const plan = mockPlan({ budget: 50_000_000 });
    plans.set(plan.plan_id, plan);
    const { router } = await openRoute(
      '/app/command-center?plan=' + plan.plan_id,
    );
    const user = userEvent.setup();
    const tour = await startTour(user);
    expect(tour.getByRole('button', { name: 'Back' })).toBeDisabled();
    expect(tour.getByText('Step 1 of 7')).toBeVisible();
    await user.click(tour.getByRole('button', { name: 'Next' }));
    expect(
      tour.getByRole('heading', { name: 'Review the buying plan' }),
    ).toHaveFocus();
    await user.click(tour.getByRole('button', { name: 'Next' }));
    await screen.findByRole('heading', { name: 'Opportunities', level: 1 });
    expect(tour.getByText('Step 3 of 7')).toBeVisible();
    expect(router.state.location.search.plan).toBe(plan.plan_id);
    await user.click(tour.getByRole('button', { name: 'Back' }));
    await screen.findByRole('heading', { name: 'Command Center', level: 1 });
    expect(tour.getByText('Step 2 of 7')).toBeVisible();
    expect(router.state.location.search.plan).toBe(plan.plan_id);
  });

  it.each(['Escape', 'Skip tour', 'Close guided demo'])(
    'persists dismissal via %s and returns focus',
    async (action) => {
      await openRoute('/app/command-center');
      const user = userEvent.setup();
      const tour = await startTour(user);
      expect(tour.getByRole('heading')).toHaveFocus();
      expect(tour.getByRole('heading')).toHaveAttribute('aria-live', 'polite');
      if (action === 'Escape') await user.keyboard('{Escape}');
      else await user.click(tour.getByRole('button', { name: action }));
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(localStorage.getItem(guidedDemoStorageKey)).toBe('dismissed');
      await waitFor(() =>
        expect(
          screen.getByRole('button', { name: 'Try guided demo' }),
        ).toHaveFocus(),
      );
    },
  );

  it('relaunches from Help after dismissal without leaving the Help modal open', async () => {
    localStorage.setItem(guidedDemoStorageKey, 'dismissed');
    const { router } = await openRoute('/app/settings');
    const user = userEvent.setup();
    await user.click(
      within(screen.getByRole('main')).getByRole('button', {
        name: 'Help & methodology',
      }),
    );
    const help = within(
      await screen.findByRole('dialog', { name: 'Help & methodology' }),
    );
    await user.click(help.getByRole('button', { name: 'Restart guided demo' }));
    const tour = within(
      await screen.findByRole('dialog', { name: 'Welcome to OptiVoyage' }),
    );
    await screen.findByRole('heading', { name: 'Command Center', level: 1 });
    expect(tour.getByText('Step 1 of 7')).toBeVisible();
    expect(tour.getByRole('heading')).toHaveFocus();
    expect(
      screen.queryByRole('dialog', { name: 'Help & methodology' }),
    ).not.toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/app/command-center');
  });

  it('keeps navigation available in a centered step when its target is absent', async () => {
    server.use(
      http.get('*/api/v1/opportunities', () =>
        HttpResponse.json({
          items: [],
          total: 0,
          limit: 20,
          offset: 0,
        }),
      ),
    );
    await openRoute('/app/command-center');
    const user = userEvent.setup();
    const tour = await startTour(user);
    await user.click(tour.getByRole('button', { name: 'Next' }));
    await user.click(tour.getByRole('button', { name: 'Next' }));
    await screen.findByRole('heading', { name: 'No opportunities match' });
    const step = screen.getByRole('dialog', {
      name: 'Find inventory to shortlist',
    });
    expect(step).toHaveAttribute('data-placement', 'center');
    expect(within(step).getByRole('button', { name: 'Next' })).toBeEnabled();
  });

  it('offers the tour once without opening a dialog and then honors dismissal', async () => {
    vi.stubEnv('VITE_GUIDED_DEMO_AUTO_OFFER', 'true');
    const first = await openRoute('/app/command-center');
    const invitation = within(
      screen.getByRole('complementary', {
        name: 'Guided demo invitation',
      }),
    );
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(localStorage.getItem(guidedDemoStorageKey)).toBe('offered');
    await userEvent.click(
      invitation.getByRole('button', { name: 'Skip tour' }),
    );
    expect(localStorage.getItem(guidedDemoStorageKey)).toBe('dismissed');
    first.unmount();
    await openRoute('/app/command-center');
    expect(
      screen.queryByRole('complementary', { name: 'Guided demo invitation' }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Try guided demo' }),
    ).toBeVisible();
  });
});
