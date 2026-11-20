import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, it, expect, vi } from 'vitest';
import { ThemeProvider } from './theme-provider';
import { useTheme } from './theme-context';
function Controls() {
  const { theme, resolvedTheme, setTheme } = useTheme();
  return (
    <>
      <output>
        {theme}/{resolvedTheme}
      </output>
      <button onClick={() => setTheme('dark')}>Dark</button>
      <button onClick={() => setTheme('light')}>Light</button>
      <button onClick={() => setTheme('system')}>System</button>
    </>
  );
}
beforeEach(() => {
  window.localStorage.clear();
});
describe('ThemeProvider', () => {
  it('toggles the html class and persists the preference', async () => {
    const user = userEvent.setup();
    render(
      <ThemeProvider>
        <Controls />
      </ThemeProvider>,
    );
    await user.click(screen.getByText('Dark'));
    expect(document.documentElement).toHaveClass('dark');
    expect(window.localStorage.getItem('optivoyage-theme')).toBe('dark');
    await user.click(screen.getByText('Light'));
    expect(document.documentElement).not.toHaveClass('dark');
  });
  it('survives storage access throwing, including the localStorage getter', async () => {
    const getter = vi
      .spyOn(window, 'localStorage', 'get')
      .mockImplementation(() => {
        throw new DOMException('Blocked', 'SecurityError');
      });
    const user = userEvent.setup();
    render(
      <ThemeProvider>
        <Controls />
      </ThemeProvider>,
    );
    await user.click(screen.getByText('Dark'));
    expect(document.documentElement).toHaveClass('dark');
    getter.mockRestore();
  });
  it('survives storage methods throwing', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    render(
      <ThemeProvider>
        <Controls />
      </ThemeProvider>,
    );
    await userEvent.click(screen.getByText('Dark'));
    expect(document.documentElement).toHaveClass('dark');
  });
  it('restores a saved preference', () => {
    window.localStorage.setItem('optivoyage-theme', 'dark');
    render(
      <ThemeProvider>
        <Controls />
      </ThemeProvider>,
    );
    expect(document.documentElement).toHaveClass('dark');
  });
  it('follows OS changes only in system mode and cleans up the listener', async () => {
    let onChange: ((event: MediaQueryListEvent) => void) | undefined;
    const remove = vi.fn();
    vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({
      matches: true,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: (
        _type: string,
        listener: EventListenerOrEventListenerObject,
      ) => {
        onChange = listener as (event: MediaQueryListEvent) => void;
      },
      removeEventListener: remove,
      dispatchEvent: vi.fn(),
    }));
    const { unmount } = render(
      <ThemeProvider>
        <Controls />
      </ThemeProvider>,
    );
    expect(document.documentElement).toHaveClass('dark');
    act(() => onChange?.({ matches: false } as MediaQueryListEvent));
    await waitFor(() =>
      expect(document.documentElement).not.toHaveClass('dark'),
    );
    await userEvent.click(screen.getByText('Dark'));
    act(() => onChange?.({ matches: false } as MediaQueryListEvent));
    expect(document.documentElement).toHaveClass('dark');
    unmount();
    expect(remove).toHaveBeenCalled();
  });
});
