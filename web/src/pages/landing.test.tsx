import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RouterProvider, createMemoryHistory } from '@tanstack/react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createAppRouter } from '@/app/router';
import { ThemeProvider } from '@/app/theme-provider';

beforeEach(() => {
  window.localStorage.clear();
});

async function openLanding() {
  const router = createAppRouter(
    createMemoryHistory({ initialEntries: ['/'] }),
  );
  await router.load();
  const view = render(
    <ThemeProvider>
      <RouterProvider router={router} />
    </ThemeProvider>,
  );
  await screen.findByRole('heading', {
    level: 1,
    name: /Right inventory\.\s*Right time\.\s*Right budget\./,
  });
  return view;
}

describe('landing page', () => {
  it('renders with reduced motion and no entrance transforms', async () => {
    const mediaMock = vi
      .spyOn(window, 'matchMedia')
      .mockImplementation((query) => ({
        matches: query.startsWith('(prefers-reduced-motion'),
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }));
    await openLanding();
    expect(mediaMock).toHaveBeenCalledWith('(prefers-reduced-motion)');
    const hero = screen.getByRole('region', {
      name: /Right inventory\.\s*Right time\.\s*Right budget\./,
    });
    for (const element of hero.querySelectorAll<HTMLElement>('[style]')) {
      expect(element.style.transform).not.toMatch(/translate/);
      expect(element.style.opacity).not.toBe('0');
    }
    expect(screen.getByText('Illustrative')).toBeInTheDocument();
  });

  it.each(['light', 'dark'])(
    'renders the full story and team in %s mode',
    async (theme) => {
      window.localStorage.setItem('optivoyage-theme', theme);
      await openLanding();
      expect(document.documentElement.classList.contains('dark')).toBe(
        theme === 'dark',
      );
      expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
      for (const heading of [
        'Rooms and seats are perishable.',
        'Five decisions. One plan.',
        'Signals in. Decisions out.',
        'Measured against the alternatives.',
        'Built for TBO scale.',
        'The people behind the plan.',
        'Ready to see the plan?',
      ])
        expect(
          screen.getByRole('heading', { level: 2, name: heading }),
        ).toBeInTheDocument();
      for (const name of [
        'Sohan Mandal',
        'Arkadyuti Kumar',
        'Samanway Chowdhury',
        'Soumyaraj Nandy',
      ]) {
        expect(
          screen.getByRole('heading', { level: 3, name }),
        ).toBeInTheDocument();
      }
      const teamSection = screen.getByRole('region', {
        name: 'The people behind the plan.',
      });
      expect(
        within(teamSection).getAllByRole('heading', { level: 3 }),
      ).toHaveLength(4);
      for (const card of teamSection.querySelectorAll('li'))
        expect(card.querySelector('p')).toBeNull();
      expect(screen.getByRole('banner')).toBeInTheDocument();
      expect(screen.getByRole('main')).toBeInTheDocument();
      expect(screen.getByRole('contentinfo')).toHaveTextContent(
        'Prototype build',
      );
    },
  );

  it('links all three console calls to action to the command center', async () => {
    await openLanding();
    const links = screen.getAllByRole('link', { name: 'Open the console' });
    expect(links).toHaveLength(3);
    for (const link of links)
      expect(link).toHaveAttribute('href', '/app/command-center');
  });

  it('publishes placeholders for every proof value without invented numbers', async () => {
    await openLanding();
    const proof = screen.getByRole('region', {
      name: 'Measured against the alternatives.',
    });
    const labels = [
      'Forecast accuracy vs seasonal naive',
      'Profit vs last-year baseline',
      'Tail risk (CVaR₉₅)',
      'Share of oracle profit',
    ];
    expect(within(proof).getAllByRole('heading', { level: 3 })).toHaveLength(4);
    for (const label of labels) {
      const tile = within(proof).getByRole('heading', {
        name: label,
      }).parentElement;
      expect(tile).not.toBeNull();
      if (!tile) throw new Error(`Missing proof tile: ${label}`);
      const value = within(tile).getByText(
        'Results publishing with the prototype',
      );
      expect(value).not.toHaveTextContent(/[\d₀-₉%₹]/);
    }
    expect(
      within(proof).getAllByText('Results publishing with the prototype'),
    ).toHaveLength(4);
  });

  it('targets existing sections with keyboard-focusable native anchors', async () => {
    const user = userEvent.setup();
    const { container } = await openLanding();
    const navigation = screen.getByRole('navigation', {
      name: 'Landing navigation',
    });
    expect(within(navigation).getAllByRole('link')).toHaveLength(4);
    for (const link of container.querySelectorAll<HTMLAnchorElement>(
      'a[href^="#"]',
    )) {
      const target = document.getElementById(link.hash.slice(1));
      expect(target).toBeInTheDocument();
      if (target?.tagName === 'SECTION')
        expect(target).toHaveAttribute('aria-labelledby');
    }
    const howLink = within(navigation).getByRole('link', {
      name: 'How it works',
    });
    howLink.focus();
    expect(howLink).toHaveFocus();
    await user.tab();
    expect(
      within(navigation).getByRole('link', { name: 'Decisions' }),
    ).toHaveFocus();
    expect(
      screen.getByRole('link', { name: 'See how it decides' }),
    ).toHaveAttribute('href', '#how-it-works');
  });

  it('shows all seven pipeline steps and the pickup feedback loop', async () => {
    await openLanding();
    const pipeline = screen.getByRole('list', { name: 'Decision pipeline' });
    expect(within(pipeline).getAllByRole('listitem')).toHaveLength(7);
    expect(
      within(pipeline)
        .getAllByRole('heading', { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual([
      'Signals',
      'Unconstrain',
      'Forecast',
      'Scenarios',
      'Optimize',
      'Price & time',
      'Live ops',
    ]);
    expect(
      screen.getByText('daily re-forecast from actual pickup'),
    ).toBeInTheDocument();
    expect(screen.getByText('₹1.35 L')).toBeInTheDocument();
    expect(screen.getByText('6%')).toBeInTheDocument();
    expect(screen.getByText(/Illustrative decision/)).toBeInTheDocument();
  });

  it('adds the sticky background after scrolling and removes its listener', async () => {
    const removeListener = vi.spyOn(window, 'removeEventListener');
    const { unmount } = await openLanding();
    const header = screen.getByRole('banner');
    expect(header).not.toHaveClass('bg-background/95');
    vi.spyOn(window, 'scrollY', 'get').mockReturnValue(40);
    act(() => {
      window.dispatchEvent(new Event('scroll'));
    });
    expect(header).toHaveClass('bg-background/95');
    unmount();
    expect(removeListener).toHaveBeenCalledWith('scroll', expect.any(Function));
  });
});
