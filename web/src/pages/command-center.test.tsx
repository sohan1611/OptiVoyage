import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { ThemeProvider } from '@/app/theme-provider';
import { usePlanningStore } from '@/api/planning-store';
import type { PlanRequest, PlanResponse } from '@/api/types';
import { mockPlan } from '@/mocks/fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { formatINR, formatPct } from '@/lib/format';
import { BuyPlanTable } from '@/components/plan/buy-plan-table';
import { buildPlanCsv } from '@/components/plan/csv';
import * as csv from '@/components/plan/csv';
import CommandCenter from './command-center';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openDesk() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={cache}>
      <ThemeProvider>
        <CommandCenter />
      </ThemeProvider>
    </QueryClientProvider>,
  );
}
async function ready() {
  return screen.findByRole('table', { name: 'Buy plan' });
}
function dataRows(table: HTMLElement) {
  return within(table)
    .getAllByRole('row')
    .filter((row) => row.hasAttribute('data-line-id'));
}
const initial = mockPlan({ budget: 50_000_000 });

describe('Command Center', () => {
  it('includes a print-only header and full plan table', async () => {
    openDesk();
    await ready();
    const print = screen.getByTestId('print-plan');
    expect(print).toHaveTextContent('As of 20 Nov 2026');
    expect(print).toHaveTextContent('Expected profit');
    expect(print.querySelectorAll('tbody tr').length).toBeGreaterThan(0);
    expect(print).toHaveAttribute('aria-hidden', 'true');
  });
  it('automatically builds the default plan and renders all six KPIs and dataset chips', async () => {
    const requests: PlanRequest[] = [];
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const body = (await request.json()) as PlanRequest;
        requests.push(body);
        return HttpResponse.json(mockPlan(body), { status: 201 });
      }),
    );
    openDesk();
    await ready();
    expect(requests).toHaveLength(1);
    expect(requests[0]).toMatchObject({ budget: 50_000_000, mode: 'fast' });
    expect(screen.getByText('As of 20 Nov 2026')).toBeInTheDocument();
    expect(screen.getByText('Preset: small')).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Budget used' }),
    ).toHaveTextContent(formatINR(initial.metrics.spend));
    expect(
      screen.getByRole('region', { name: 'Expected profit' }),
    ).toHaveTextContent(formatINR(initial.metrics.expected_profit));
    expect(
      screen.getByRole('region', { name: 'Expected ROI' }),
    ).toHaveTextContent(formatPct(initial.metrics.expected_roi));
    expect(
      screen.getByRole('region', { name: 'Expected sell-through' }),
    ).toHaveTextContent(formatPct(initial.metrics.expected_sell_through));
    expect(
      screen.getByRole('region', { name: 'Expected unsold cost' }),
    ).toHaveTextContent(formatINR(initial.metrics.expected_unsold_cost));
    expect(screen.getByRole('region', { name: 'Lines' })).toHaveTextContent(
      '48',
    );
    expect(
      screen.getByRole('progressbar', { name: 'Budget utilization' }),
    ).toHaveAttribute(
      'aria-valuenow',
      String(initial.metrics.budget_utilization * 100),
    );
    expect(
      screen.getByRole('img', { name: 'Inventory spend by destination' }),
    ).toBeInTheDocument();
    expect(usePlanningStore.getState().budget).toBe(50_000_000);
  });
  it('sends INR 25,000,000 for 2.5 Cr and updates the KPIs and shared budget', async () => {
    const requests: PlanRequest[] = [];
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const body = (await request.json()) as PlanRequest;
        requests.push(body);
        return HttpResponse.json(mockPlan(body), { status: 201 });
      }),
    );
    openDesk();
    await ready();
    const user = userEvent.setup();
    const input = screen.getByRole('textbox', { name: 'Maximum buy budget' });
    await user.clear(input);
    await user.type(input, '2.5 Cr');
    await user.click(screen.getByRole('button', { name: 'Optimize' }));
    await waitFor(() => expect(requests.at(-1)?.budget).toBe(25_000_000));
    await ready();
    expect(
      screen.getByRole('region', { name: 'Budget used' }),
    ).toHaveTextContent(
      formatINR(mockPlan({ budget: 25_000_000 }).metrics.spend),
    );
    expect(usePlanningStore.getState().budget).toBe(25_000_000);
    expect(
      screen.getByRole('region', { name: 'Expected profit' }),
    ).toHaveTextContent(
      formatINR(mockPlan({ budget: 25_000_000 }).metrics.expected_profit),
    );
  });
  it('sorts by expected profit by default, reverses sorting and opens line details on a row click', async () => {
    openDesk();
    const table = await ready();
    const ordered = [...initial.lines].sort(
      (a, b) => b.expected_profit - a.expected_profit,
    );
    expect(
      dataRows(table).map((row) => row.getAttribute('data-line-id')),
    ).toEqual(ordered.map((line) => line.line_id));
    expect(
      within(table).getByRole('columnheader', { name: 'Expected profit' }),
    ).toHaveAttribute('aria-sort', 'descending');
    await userEvent.click(
      within(table).getByRole('button', { name: 'Expected profit' }),
    );
    expect(
      dataRows(table).map((row) => row.getAttribute('data-line-id')),
    ).toEqual([...ordered].reverse().map((line) => line.line_id));
    const selected = ordered.at(-1)!;
    await userEvent.click(dataRows(table)[0]!);
    const detail = await screen.findByRole('dialog', {
      name: selected.product_name,
    });
    for (const label of [
      'P10 demand',
      'P50 demand',
      'P90 demand',
      'Critical ratio',
      'Salvage value',
      'Offer ID',
    ])
      expect(within(detail).getByText(label)).toBeInTheDocument();
    expect(detail).toHaveTextContent(selected.reasons[0]!.label);
    expect(detail).toHaveTextContent(selected.offer_id);
    await userEvent.keyboard('{Escape}');
    await waitFor(() =>
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument(),
    );
    const product = within(dataRows(table)[0]!).getByRole('button');
    product.focus();
    await userEvent.keyboard('{Enter}');
    expect(
      await screen.findByRole('dialog', { name: selected.product_name }),
    ).toBeInTheDocument();
  });
  it('exports CSV with BOM, headers, all plan lines and raw rupee amounts', async () => {
    const download = vi
      .spyOn(csv, 'downloadPlanCsv')
      .mockImplementation(() => undefined);
    openDesk();
    await ready();
    await userEvent.click(screen.getByRole('button', { name: 'Export CSV' }));
    expect(download).toHaveBeenCalledWith(initial.lines, initial.plan_id);
    const result = buildPlanCsv(download.mock.calls[0]![0]);
    expect(result.charCodeAt(0)).toBe(0xfeff);
    const rows = result.slice(1).split('\r\n');
    expect(rows[0]).toContain(
      '"Destination","Product","Kind","Travel week","Quantity","Unit cost","Sell price","Spend","Expected profit"',
    );
    expect(rows).toHaveLength(initial.lines.length + 1);
    expect(rows[1]).toContain(
      `,${initial.lines[0]!.unit_cost},${initial.lines[0]!.selling_price},${initial.lines[0]!.spend},`,
    );
    expect(result).not.toContain('₹');
  });
  it('validates the budget without sending a new request and supports presets', async () => {
    openDesk();
    await ready();
    const user = userEvent.setup();
    const input = screen.getByRole('textbox', { name: 'Maximum buy budget' });
    await user.clear(input);
    await user.type(input, '49 L');
    await user.click(screen.getByRole('button', { name: 'Optimize' }));
    expect(screen.getByRole('alert')).toHaveTextContent(
      'between ₹50 L and ₹25 Cr',
    );
    expect(usePlanningStore.getState().budget).toBe(50_000_000);
    await user.click(screen.getByRole('button', { name: '₹1.00 Cr' }));
    expect(input).toHaveValue('₹1,00,00,000.00');
    await user.click(screen.getByRole('button', { name: 'Optimize' }));
    await ready();
    expect(usePlanningStore.getState().budget).toBe(10_000_000);
  });
  it('shows skeletons while a plan is being created', async () => {
    let complete: ((plan: PlanResponse) => void) | undefined;
    const pending = new Promise<PlanResponse>((resolve) => {
      complete = resolve;
    });
    server.use(
      http.post('*/api/v1/plans', async () =>
        HttpResponse.json(await pending, { status: 201 }),
      ),
    );
    openDesk();
    expect(
      await screen.findByRole('status', { name: 'Building buy plan' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Budget used' }),
    ).not.toHaveTextContent('₹');
    expect(
      await screen.findByRole('button', { name: 'Optimizing…' }),
    ).toBeDisabled();
    complete!(initial);
    await ready();
  });
  it('shows the problem title and detail and retries a failed plan', async () => {
    server.use(
      http.post(
        '*/api/v1/plans',
        () => problem(503, 'Planner unavailable', 'Please retry this budget.'),
        { once: true },
      ),
    );
    openDesk();
    const error = await screen.findByRole('alert');
    expect(error).toHaveTextContent('Planner unavailable');
    expect(error).toHaveTextContent('Please retry this budget.');
    await userEvent.click(within(error).getByRole('button', { name: 'Retry' }));
    await ready();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
  it('retries metadata errors before creating the default plan', async () => {
    server.use(
      http.get(
        '*/api/v1/meta',
        () => problem(503, 'Dataset unavailable', 'Bootstrap a dataset first.'),
        { once: true },
      ),
    );
    openDesk();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Dataset unavailable',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await ready();
  });
  it('shows an empty state for a plan with no lines', async () => {
    const empty = mockPlan({ budget: 50_000_000, destination_ids: [] });
    server.use(
      http.post('*/api/v1/plans', () =>
        HttpResponse.json(empty, { status: 201 }),
      ),
    );
    openDesk();
    expect(
      await screen.findByRole('heading', {
        name: 'No inventory fits this plan',
      }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Expected ROI' }),
    ).toHaveTextContent('0.0%');
  });
  it('virtualizes large plans and retains all rows for export', async () => {
    const large = {
      ...initial,
      lines: Array.from({ length: 240 }, (_, index) => ({
        ...initial.lines[index % initial.lines.length]!,
        line_id: `virtual-${index}`,
      })),
    };
    const height = vi
      .spyOn(HTMLElement.prototype, 'clientHeight', 'get')
      .mockReturnValue(620);
    const width = vi
      .spyOn(HTMLElement.prototype, 'clientWidth', 'get')
      .mockReturnValue(1000);
    render(<BuyPlanTable plan={large} />);
    const table = screen.getByRole('table', { name: 'Buy plan' });
    await waitFor(() => expect(dataRows(table).length).toBeGreaterThan(0));
    expect(dataRows(table).length).toBeLessThan(100);
    expect(table).toHaveAttribute('aria-rowcount', '241');
    const region = screen.getByRole('region', { name: 'Buy plan rows' });
    fireEvent.scroll(region, { target: { scrollTop: 9000 } });
    await waitFor(() =>
      expect(
        Number(dataRows(table)[0]?.getAttribute('aria-rowindex')),
      ).toBeGreaterThan(100),
    );
    expect(buildPlanCsv(large.lines).split('\r\n')).toHaveLength(241);
    height.mockRestore();
    width.mockRestore();
  });
});
