import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { ThemeProvider } from '@/app/theme-provider';
import { useTheme } from '@/app/theme-context';
const mocks = vi.hoisted(() => ({
  setOption: vi.fn(),
  getOption: vi.fn(),
  dispose: vi.fn(),
  resize: vi.fn(),
  showLoading: vi.fn(),
  hideLoading: vi.fn(),
  on: vi.fn(),
  off: vi.fn(),
  registerTheme: vi.fn(),
  init: vi.fn(),
}));
vi.mock('echarts/core', () => ({
  use: vi.fn(),
  registerTheme: mocks.registerTheme,
  init: mocks.init.mockImplementation(() => ({
    setOption: mocks.setOption,
    getOption: mocks.getOption,
    dispose: mocks.dispose,
    resize: mocks.resize,
    showLoading: mocks.showLoading,
    hideLoading: mocks.hideLoading,
    on: mocks.on,
    off: mocks.off,
  })),
}));
import { EChart } from './EChart';
function DarkButton() {
  const { setTheme } = useTheme();
  return <button onClick={() => setTheme('dark')}>Dark chart</button>;
}
describe('EChart lifecycle', () => {
  it('initializes, updates, wires events, and disposes on unmount', () => {
    const click = vi.fn();
    const { rerender, unmount } = render(
      <ThemeProvider>
        <EChart
          option={{ series: [] }}
          ariaLabel="Demand preview"
          summary="Accessible chart data summary"
          loading
          onEvents={{ click }}
        />
      </ThemeProvider>,
    );
    expect(screen.getByRole('img', { name: 'Demand preview' })).toHaveAttribute(
      'aria-busy',
      'true',
    );
    expect(
      screen.getByRole('img', { name: 'Demand preview' }),
    ).toHaveAccessibleDescription('Accessible chart data summary');
    expect(screen.getByText('Accessible chart data summary')).toHaveClass(
      'sr-only',
    );
    expect(
      screen.getByRole('img', { name: 'Demand preview' }),
    ).toHaveAccessibleDescription('Accessible chart data summary');
    expect(screen.getByText('Accessible chart data summary')).toHaveClass(
      'sr-only',
    );
    expect(mocks.init).toHaveBeenCalled();
    expect(mocks.showLoading).toHaveBeenCalled();
    expect(mocks.on).toHaveBeenCalledWith('click', click);
    rerender(
      <ThemeProvider>
        <EChart
          option={{ series: [], animation: false }}
          ariaLabel="Demand preview"
          summary="Accessible chart data summary"
        />
      </ThemeProvider>,
    );
    expect(mocks.hideLoading).toHaveBeenCalled();
    expect(mocks.off).toHaveBeenCalledWith('click', click);
    expect(mocks.setOption).toHaveBeenLastCalledWith(
      expect.objectContaining({
        animation: false,
        aria: { enabled: true, label: { description: 'Demand preview' } },
      }),
      { notMerge: true },
    );
    unmount();
    expect(mocks.dispose).toHaveBeenCalled();
  });
  it('announces the displayed weeks when the range slider changes', () => {
    render(
      <ThemeProvider>
        <EChart
          ariaLabel="Weekly demand"
          summary="Observed and forecast demand"
          describeTimeRange
          option={{
            xAxis: { type: 'time' },
            dataZoom: [
              {
                type: 'slider',
                startValue: Date.parse('2026-11-23'),
                endValue: Date.parse('2026-12-21'),
              },
            ],
            series: [{ type: 'line', data: [[Date.parse('2026-12-07'), 10]] }],
          }}
        />
      </ThemeProvider>,
    );
    const chart = screen.getByRole('img', { name: 'Weekly demand' });
    expect(chart).toHaveAccessibleDescription(
      /Selected range 2026-11-23 to 2026-12-21/,
    );
    mocks.getOption.mockReturnValue({
      dataZoom: [
        {
          startValue: Date.parse('2026-12-07'),
          endValue: Date.parse('2026-12-14'),
        },
      ],
    });
    const update = mocks.on.mock.calls.findLast(
      ([event]) => event === 'datazoom',
    )?.[1] as () => void;
    act(update);
    expect(chart).toHaveAccessibleDescription(
      /Selected range 2026-12-07 to 2026-12-14/,
    );
  });
  it('toggles an accessible table with categories and formatted series values', async () => {
    render(
      <ThemeProvider>
        <EChart
          ariaLabel="Weekly profit"
          summary="Two strategies by week"
          option={{
            xAxis: { type: 'category', data: ['Week A', 'Week B'] },
            yAxis: { type: 'value', name: 'Profit (INR)' },
            legend: {},
            series: [
              { type: 'bar', name: 'Baseline', data: [135_214, 0] },
              { type: 'bar', name: 'Selected', data: [-130, null] },
            ],
          }}
        />
      </ThemeProvider>,
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'View as table' }),
    );
    const table = screen.getByRole('table', { name: 'Weekly profit data' });
    expect(table).toHaveTextContent('Baseline (INR)');
    expect(table).toHaveTextContent('Selected (INR)');
    expect(screen.getByRole('row', { name: /Week A/ })).toHaveTextContent(
      '₹1.35 L (₹1,35,214)',
    );
    expect(screen.getByRole('row', { name: /Week A/ })).toHaveTextContent(
      '−₹130',
    );
    expect(screen.getByRole('row', { name: /Week B/ })).toHaveTextContent('₹0');
    expect(screen.getByRole('row', { name: /Week B/ })).toHaveTextContent('—');
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'View as chart' }),
    );
    expect(screen.getByRole('img', { name: 'Weekly profit' })).toBeVisible();
  });
  it('reconstructs the chart when the app changes theme', async () => {
    window.localStorage.setItem('optivoyage-theme', 'light');
    const { unmount } = render(
      <ThemeProvider>
        <DarkButton />
        <EChart
          option={{}}
          ariaLabel="Theme preview"
          summary="Accessible chart data summary"
        />
      </ThemeProvider>,
    );
    await userEvent.click(screen.getByText('Dark chart'));
    expect(mocks.registerTheme).toHaveBeenLastCalledWith(
      'optivoyage-dark',
      expect.objectContaining({ darkMode: true }),
    );
    expect(mocks.dispose).toHaveBeenCalled();
    unmount();
  });
  it('disables animation for reduced motion', () => {
    vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({
      matches: query.includes('prefers-reduced-motion'),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    render(
      <ThemeProvider>
        <EChart
          option={{ animation: true }}
          ariaLabel="Reduced motion"
          summary="Accessible chart data summary"
        />
      </ThemeProvider>,
    );
    expect(mocks.setOption).toHaveBeenLastCalledWith(
      expect.objectContaining({
        animation: false,
        aria: { enabled: true, label: { description: 'Reduced motion' } },
      }),
      { notMerge: true },
    );
  });
});
