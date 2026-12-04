import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { renderWorkspace } from '@/test/render-workspace';
import { usePlanningStore } from '@/api/planning-store';
import { api } from '@/api/client';
import type { PlanRequest, PlanResponse } from '@/api/types';
import { meta, mockPlan } from '@/mocks/fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { plans } from '@/mocks/optimizer-fixtures';
import {
  builtInPreferences,
  savePlanningPreferences,
} from '@/lib/planning-preferences';
import { rememberPlan, usePlanLibrary } from '@/lib/plan-library';
import { toast } from 'sonner';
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
function openDesk(search = '') {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return renderWorkspace('/app/command-center', CommandCenter, cache, search);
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
  it('loads the URL-selected plan without recreating it and applies preferences only to a new request', async () => {
    const original = mockPlan({ budget: 40_000_000 });
    plans.set(original.plan_id, original);
    const recent = mockPlan({ budget: 30_000_000 });
    plans.set(recent.plan_id, recent);
    rememberPlan(recent.plan_id);
    savePlanningPreferences({
      ...builtInPreferences,
      budget: 25_000_000,
      risk_profile: 'Risk-averse',
      max_destination_share: 0.4,
    });
    const create = vi.fn();
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const body = (await request.json()) as PlanRequest;
        create(body);
        const newPlan = mockPlan(body);
        plans.set(newPlan.plan_id, newPlan);
        return HttpResponse.json(newPlan, { status: 201 });
      }),
    );
    const existing = openDesk('?plan=' + original.plan_id);
    await ready();
    expect(
      screen.getByRole('textbox', { name: 'Maximum buy budget' }),
    ).toHaveValue('₹4,00,00,000');
    expect(create).not.toHaveBeenCalled();
    expect(
      screen.getByRole('button', {
        name: 'Download draft purchase manifest (CSV)',
      }),
    ).toBeEnabled();
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Selected plan' }),
      recent.plan_id,
    );
    await ready();
    expect(
      screen.getByRole('textbox', { name: 'Maximum buy budget' }),
    ).toHaveValue('₹3,00,00,000');
    expect(create).not.toHaveBeenCalled();
    existing.unmount();
    openDesk();
    await ready();
    expect(create).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        budget: 25_000_000,
        risk_aversion: 1,
        max_destination_share: 0.4,
      }),
    );
  });

  it('maps a 422 problem to the budget and keeps the selected plan available', async () => {
    openDesk();
    const table = await ready();
    server.use(
      http.post('*/api/v1/plans', () =>
        HttpResponse.json(
          {
            type: 'about:blank',
            title: 'Unprocessable Entity',
            status: 422,
            detail: 'Request validation failed.',
            errors: [
              {
                loc: ['body', 'budget'],
                msg: 'The budget exceeds the available limit.',
              },
            ],
          },
          { status: 422 },
        ),
      ),
    );
    const input = screen.getByRole('textbox', { name: 'Maximum buy budget' });
    fireEvent.change(input, { target: { value: '3 Cr' } });
    await userEvent.click(
      screen.getByRole('button', { name: 'Run optimization' }),
    );
    await screen.findByText('The budget exceeds the available limit.');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(
      screen.getByRole('button', { name: 'Run optimization' }),
    ).toBeDisabled();
    expect(screen.getByRole('table', { name: 'Buy plan' })).toBe(table);
    expect(usePlanningStore.getState().budget).toBe(50_000_000);
    fireEvent.change(input, { target: { value: '2 Cr' } });
    expect(
      screen.getByRole('button', { name: 'Run optimization' }),
    ).toBeEnabled();
  });
  it('includes a print-only header and full plan table', async () => {
    openDesk();
    await ready();
    const print = screen.getByTestId('print-plan');
    expect(print).toHaveTextContent(
      'Simulated data · small · as of 20 Nov 2026',
    );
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
        const plan = mockPlan(body);
        plans.set(plan.plan_id, plan);
        return HttpResponse.json(plan, { status: 201 });
      }),
    );
    openDesk();
    await ready();
    expect(requests).toHaveLength(1);
    expect(requests[0]).toMatchObject({ budget: 50_000_000, mode: 'fast' });
    expect(
      screen.getByRole('region', { name: 'Planned spend' }),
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
      screen.getByRole('region', { name: 'Expected unsold inventory cost' }),
    ).toHaveTextContent(formatINR(initial.metrics.expected_unsold_cost));
    expect(
      screen.getByRole('region', { name: 'Planned lines' }),
    ).toHaveTextContent('48');
    expect(
      screen.getByRole('progressbar', { name: 'Budget utilization' }),
    ).toHaveAttribute(
      'aria-valuenow',
      String(initial.metrics.budget_utilization * 100),
    );
    expect(
      screen.getByRole('list', { name: 'Inventory spend by destination' }),
    ).toBeInTheDocument();
    const solver = screen.getByRole('group', {
      name: 'Plan method and solver',
    });
    expect(
      within(solver).getByLabelText('Solver status: Fast heuristic'),
    ).toBeVisible();
    expect(solver).toHaveTextContent('Solve time');
    expect(usePlanningStore.getState().budget).toBe(50_000_000);
  });
  it('sends INR 25,000,000 for 2.5 Cr and updates the KPIs and shared budget', async () => {
    const requests: PlanRequest[] = [];
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const body = (await request.json()) as PlanRequest;
        requests.push(body);
        const plan = mockPlan(body);
        plans.set(plan.plan_id, plan);
        return HttpResponse.json(plan, { status: 201 });
      }),
    );
    openDesk();
    await ready();
    const user = userEvent.setup();
    const input = screen.getByRole('textbox', { name: 'Maximum buy budget' });
    await user.clear(input);
    await user.type(input, '2.5 Cr');
    await user.click(screen.getByRole('button', { name: 'Run optimization' }));
    await waitFor(() => expect(requests.at(-1)?.budget).toBe(25_000_000));
    await ready();
    expect(
      screen.getByRole('region', { name: 'Planned spend' }),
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
    expect(download).toHaveBeenCalledWith(initial.lines, initial.plan_id, meta);
    const result = buildPlanCsv(download.mock.calls[0]![0], meta);
    expect(result.charCodeAt(0)).toBe(0xfeff);
    const rows = result.slice(1).split('\r\n');
    expect(rows[1]).toContain(
      '"Destination","Product","Kind","Travel week","Quantity","Unit cost","Sell price","Spend","Expected profit"',
    );
    expect(rows).toHaveLength(initial.lines.length + 2);
    expect(rows[2]).toContain(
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
    expect(
      screen.getByRole('button', { name: 'Run optimization' }),
    ).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent(
      'between ₹50 L (₹50,00,000) and ₹25 Cr (₹25,00,00,000)',
    );
    expect(usePlanningStore.getState().budget).toBe(50_000_000);
    await user.click(screen.getByRole('button', { name: '₹1.00 Cr' }));
    expect(input).toHaveValue('₹1,00,00,000');
    await user.click(screen.getByRole('button', { name: 'Run optimization' }));
    await ready();
    expect(usePlanningStore.getState().budget).toBe(10_000_000);
  });
  it('ranks the earliest buy deadline, aggregates concentration and prefers reported tail risk', async () => {
    const plan = mockPlan({ budget: 25_000_000 });
    const supplier = plan.lines[0]!;
    plan.lines = plan.lines.slice(0, 7).map((line, index) => ({
      ...line,
      supplier_id: index < 2 ? supplier.supplier_id : line.supplier_id + index,
      supplier_name:
        index < 2 ? supplier.supplier_name : line.supplier_name + index,
      order_deadline:
        ['2026-11-16', '2026-11-20', '2026-11-24', '2026-11-30'][index] ??
        '2026-12-07',
      deadline_status:
        (['expired', 'due_today', 'due_this_week', 'upcoming'] as const)[
          index
        ] ?? 'upcoming',
      spend: 10_000,
      expected_profit: index * 100,
    }));
    plan.metrics.spend = 70_000;
    plan.metrics.cvar_95 = 900;
    plan.allocation.by_destination = [
      {
        key: 'a',
        label: 'Largest city',
        spend: 40_000,
        units: 5,
        expected_profit: 300,
      },
      {
        key: 'b',
        label: 'Other city',
        spend: 30_000,
        units: 4,
        expected_profit: 200,
      },
    ];
    plans.set(plan.plan_id, plan);
    openDesk('?plan=' + plan.plan_id);
    const summary = within(
      await screen.findByRole('region', { name: 'What to do next' }),
    );
    const deadline = await summary.findByRole('heading', {
      name: /2 lines due this week — order by Friday 20 Nov 2026/,
    });
    expect(deadline).toHaveTextContent(formatINR(20_000));
    expect(
      summary.getByRole('heading', {
        name: /1 line expired on the current clock/,
      }),
    ).toHaveTextContent(formatINR(10_000));
    expect(summary.getByText('Due today', { exact: true })).toBeVisible();
    expect(summary.getByText('Expired', { exact: true })).toBeVisible();
    expect(summary.getByText('Upcoming', { exact: true })).toBeVisible();
    expect(summary.getByText('used')).toHaveTextContent(formatINR(70_000));
    expect(summary.getByText('unused')).toHaveTextContent(
      formatINR(24_930_000),
    );
    expect(
      summary.getByText('Tail loss (CVaR₉₅)').closest('div'),
    ).toHaveTextContent(formatINR(900));
    expect(
      summary.getByText('Expected unsold inventory cost').closest('div'),
    ).toHaveTextContent(formatINR(plan.metrics.expected_unsold_cost));
    expect(
      summary.getByRole('link', { name: 'Review due lines' }),
    ).toHaveAttribute(
      'href',
      '/app/command-center?plan=' + plan.plan_id + '&deadline=due#buy-plan',
    );
    expect(
      summary.getByRole('link', { name: /Largest city · 57.1%/ }),
    ).toBeVisible();
    expect(
      summary.getByRole('link', { name: supplier.supplier_name + ' · 28.6%' }),
    ).toBeVisible();
    expect(
      summary
        .getAllByRole('listitem')
        .map((item) =>
          within(item)
            .getAllByRole('link')[0]!
            .textContent?.replace(/\s+/g, ' '),
        ),
    ).toEqual(
      plan.lines
        .slice(2)
        .reverse()
        .map((line) => line.product_name),
    );
    expect(
      summary.getByRole('link', { name: 'Open Risk Lab' }),
    ).toHaveAttribute('href', '/app/risk?plan=' + plan.plan_id);
    const table = await ready();
    for (const status of [
      'Expired',
      'Due today',
      'Due this week',
      'Upcoming',
    ]) {
      expect(
        within(table).getAllByText(status, { exact: true })[0],
      ).toBeVisible();
    }
    await userEvent.click(
      summary.getByRole('link', { name: 'Review due lines' }),
    );
    await waitFor(() => expect(dataRows(table)).toHaveLength(2));
    expect(
      dataRows(table)
        .map((row) => row.dataset.lineId)
        .sort(),
    ).toEqual(
      plan.lines
        .slice(1, 3)
        .map((line) => line.line_id)
        .sort(),
    );
  });

  it('explains a changed decision clock and replans with the selected request', async () => {
    const plan = {
      ...mockPlan({ budget: 25_000_000, risk_aversion: 1 }),
      as_of: '2026-11-13',
    };
    plans.set(plan.plan_id, plan);
    const submit = vi.spyOn(api, 'fastPlan');
    openDesk('?plan=' + plan.plan_id);
    expect(
      await screen.findByText(
        'This plan was made as of 13 Nov 2026. The workspace is as of 20 Nov 2026.',
      ),
    ).toBeVisible();
    await userEvent.click(
      screen.getByRole('button', { name: 'Replan for the workspace date' }),
    );
    await waitFor(() =>
      expect(submit).toHaveBeenCalledWith(
        expect.objectContaining({
          budget: 25_000_000,
          risk_aversion: 1,
          mode: 'fast',
        }),
      ),
    );
    await waitFor(() =>
      expect(
        screen.queryByText(/This plan was made as of/),
      ).not.toBeInTheDocument(),
    );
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
      await screen.findByRole('status', { name: 'Loading decision summary' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('status', { name: 'Loading buy plan' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Planned spend' }),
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
    expect(
      screen.queryByRole('table', { name: 'Buy plan' }),
    ).not.toBeInTheDocument();
    const summary = within(
      screen.getByRole('region', { name: 'What to do next' }),
    );
    expect(
      summary.getByText('No purchases recommended for this plan.'),
    ).toBeVisible();
    expect(summary.getByText('Expected unsold inventory cost')).toBeVisible();
    expect(summary.getByText(/Not computed for fast plans/)).toBeVisible();
    // ROI is undefined when nothing is bought.
    expect(
      screen.getByRole('region', { name: 'Expected ROI' }),
    ).toHaveTextContent('—');
    expect(
      screen.getByText(/No purchase improves risk-adjusted profit/),
    ).toBeInTheDocument();
  });
  it('filters excluded offers, links binding constraints, and excludes from the diagnostic table', async () => {
    const excludedIds = initial.lines.slice(0, 2).map((line) => line.offer_id);
    const plan = mockPlan({
      budget: 50_000_000,
      include_offer_ids: [initial.lines[2]!.offer_id],
    });
    const [first, second] = plan.excluded.filter((offer) =>
      excludedIds.includes(offer.offer_id),
    );
    plan.excluded = [
      {
        ...first!,
        reason: 'supplier_cap',
        detail: 'Supplier has reached its cap.',
      },
      {
        ...second!,
        reason: 'negative_margin',
        detail: 'Expected proceeds fall below cost.',
      },
    ];
    plan.constraints = [
      {
        name: 'supplier_share',
        limit: 0.2,
        used: 0.2,
        slack: 0,
        binding: true,
        detail: 'Supplier reached its cap.',
      },
    ];
    plans.set(plan.plan_id, plan);
    const create = vi.fn();
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const input = (await request.json()) as PlanRequest;
        create(input);
        const result = mockPlan(input);
        plans.set(result.plan_id, result);
        return HttpResponse.json(result, { status: 201 });
      }),
    );
    openDesk('?plan=' + plan.plan_id);
    await screen.findByRole('heading', { name: 'Why this plan' });
    expect(
      screen.getByRole('link', { name: 'Plan diagnostics' }),
    ).toHaveAttribute(
      'href',
      '/app/command-center?plan=' + plan.plan_id + '#plan-diagnostics',
    );
    const constraints = within(
      screen.getByRole('table', { name: 'Plan constraints' }),
    );
    expect(
      constraints.getByRole('row', { name: /Supplier share cap/ }),
    ).toHaveTextContent('20.00%');
    expect(
      constraints.getByRole('row', { name: /Supplier share cap/ }),
    ).toHaveTextContent('Binding');
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Exclusion reason' }),
      'negative_margin',
    );
    const table = within(screen.getByRole('table', { name: 'Not selected' }));
    expect(table.getAllByRole('row')).toHaveLength(2);
    expect(table.getByText('Expected proceeds fall below cost.')).toBeVisible();
    await userEvent.click(
      table.getByRole('button', { name: 'Exclude this offer' }),
    );
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({
          include_offer_ids: plan.request.include_offer_ids,
          exclude_offer_ids: [second!.offer_id],
        }),
      ),
    );
  });

  it('shows the legacy diagnostics message for a saved plan with both arrays empty', async () => {
    const old = { ...initial, constraints: [], excluded: [] };
    plans.set(old.plan_id, old);
    openDesk('?plan=' + old.plan_id);
    expect(
      await screen.findByText('Diagnostics not available for this saved plan'),
    ).toBeVisible();
    expect(
      screen.queryByRole('table', { name: 'Plan constraints' }),
    ).not.toBeInTheDocument();
  });

  it('keeps the previous plan and maps a cap-related lock failure to the quantity field', async () => {
    plans.set(initial.plan_id, initial);
    openDesk('?plan=' + initial.plan_id);
    const table = await ready();
    const row = dataRows(table)[0]!;
    const line = initial.lines.find(
      (entry) => entry.line_id === row.dataset.lineId,
    )!;
    await userEvent.click(within(row).getByRole('button'));
    const dialog = within(await screen.findByRole('dialog'));
    const input = dialog.getByRole('spinbutton', {
      name: 'Keep at least this many units',
    });
    const lock = dialog.getByRole('button', {
      name: 'Lock quantity and re-plan',
    });
    await waitFor(() => expect(lock).toBeEnabled());
    expect(input).toHaveAttribute('min', String(line.lot_size));
    expect(input).toHaveAttribute('step', String(line.lot_size));
    expect(input).toHaveAttribute('max', '50000');
    const validation =
      'locked_quantities exceeds max_supplier_share for ' + line.supplier_id;
    const create = vi.fn();
    server.use(
      http.post(
        '*/api/v1/plans',
        async ({ request }) => {
          create(await request.json());
          return problem(422, 'Invalid offer controls', validation);
        },
        { once: true },
      ),
    );
    fireEvent.change(input, { target: { value: String(line.lot_size) } });
    await userEvent.click(lock);
    await waitFor(() => expect(input).toHaveAccessibleDescription(validation));
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({
        locked_quantities: { [line.offer_id]: line.lot_size },
      }),
    );
    await userEvent.keyboard('{Escape}');
    await waitFor(() =>
      expect(screen.getByRole('table', { name: 'Buy plan' })).toBe(table),
    );
    await userEvent.click(within(row).getByRole('button'));
    const retry = within(await screen.findByRole('dialog'));
    fireEvent.change(retry.getByRole('spinbutton'), {
      target: { value: String(line.lot_size) },
    });
    await userEvent.click(
      retry.getByRole('button', { name: 'Lock quantity and re-plan' }),
    );
    const remove = await screen.findByRole('button', {
      name: 'Remove quantity lock for ' + line.offer_id,
    });
    expect(remove).toBeEnabled();
    await userEvent.click(remove);
    await waitFor(() => expect(remove).not.toBeInTheDocument());
  });

  it('excludes a purchased offer from the line sheet and clears its conflicting lock', async () => {
    const original = initial.lines[0]!;
    const plan = mockPlan({
      budget: 50_000_000,
      locked_quantities: { [original.offer_id]: original.lot_size },
    });
    plans.set(plan.plan_id, plan);
    const line = plan.lines.find(
      (entry) => entry.offer_id === original.offer_id,
    )!;
    const create = vi.fn();
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const input = (await request.json()) as PlanRequest;
        create(input);
        const result = mockPlan(input);
        plans.set(result.plan_id, result);
        return HttpResponse.json(result, { status: 201 });
      }),
    );
    openDesk(`?plan=${plan.plan_id}&line=${line.line_id}`);
    const dialog = within(
      await screen.findByRole('dialog', { name: line.product_name }),
    );
    expect(
      dialog.getByText('Excluding clears this offer’s lock.'),
    ).toBeVisible();
    await userEvent.click(
      dialog.getByRole('button', { name: 'Exclude this offer' }),
    );
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({
          exclude_offer_ids: [line.offer_id],
          locked_quantities: null,
        }),
      ),
    );
    await screen.findByRole('button', {
      name: 'Remove exclusion for ' + line.offer_id,
    });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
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
    renderWorkspace(
      '/app/command-center',
      () => <BuyPlanTable plan={large} />,
      new QueryClient(),
    );
    const table = await screen.findByRole('table', { name: 'Buy plan' });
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
    expect(buildPlanCsv(large.lines).split('\r\n')).toHaveLength(242);
    height.mockRestore();
    width.mockRestore();
  });
});

describe('Command Center with a plan the server no longer has', () => {
  it('forgets the missing plan, explains why and builds a fresh plan', async () => {
    const notice = vi.spyOn(toast, 'info');
    rememberPlan('vanished-plan');
    const created: PlanRequest[] = [];
    server.use(
      http.post('*/api/v1/plans', async ({ request }) => {
        const body = (await request.json()) as PlanRequest;
        created.push(body);
        const plan = mockPlan(body);
        plans.set(plan.plan_id, plan);
        return HttpResponse.json(plan, { status: 201 });
      }),
    );
    openDesk('?plan=vanished-plan');
    await ready();
    expect(created).toHaveLength(1);
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
    expect(
      usePlanLibrary.getState().entries.map((entry) => entry.id),
    ).not.toContain('vanished-plan');
    expect(notice).toHaveBeenCalledWith(
      'That plan is no longer on the server',
      expect.objectContaining({ id: 'missing-plan' }),
    );
  });

  it('builds another plan when a missing library entry is selected after the default loads', async () => {
    rememberPlan('expired-picker-plan');
    const create = vi.spyOn(api, 'fastPlan');
    const { history } = openDesk();
    await ready();
    expect(create).toHaveBeenCalledTimes(1);
    const notice = vi.spyOn(toast, 'info');

    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Selected plan' }),
      'expired-picker-plan',
    );
    await waitFor(() => expect(notice).toHaveBeenCalled());
    await waitFor(() => expect(create).toHaveBeenCalledTimes(2));
    expect(await ready()).toBeVisible();
    const selected = new URLSearchParams(history.location.search).get('plan');
    expect(selected).toEqual(expect.any(String));
    expect(selected).not.toBe('expired-picker-plan');
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
  });
});
