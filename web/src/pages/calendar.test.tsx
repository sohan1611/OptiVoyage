import { QueryClient } from '@tanstack/react-query';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { toast } from 'sonner';
import { api } from '@/api/client';
import { calendarSearch, monday } from '@/components/calendar/search';
import { rememberPlan, usePlanLibrary } from '@/lib/plan-library';
import { mockPlan } from '@/mocks/fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import { renderWorkspace } from '@/test/render-workspace';
import Calendar from './calendar';

function openCalendar(search = '') {
  return renderWorkspace(
    '/app/calendar',
    Calendar,
    new QueryClient({
      defaultOptions: { queries: { retry: false } },
    }),
    search,
  );
}

describe('Procurement calendar', () => {
  it('snaps both date bounds to ISO Mondays and validates item kinds', () => {
    expect(monday('2026-11-22')).toBe('2026-11-16');
    expect(monday('2026-11-30')).toBe('2026-11-30');
    expect(monday('2026-02-30')).toBeUndefined();
    expect(
      calendarSearch({
        from: '2026-12-02',
        to: '2026-12-13',
        kinds: ['event', 'bogus', 'event'],
      }),
    ).toMatchObject({
      from: '2026-11-30',
      to: '2026-12-07',
      kinds: ['event'],
    });
  });

  it('writes plan, destination, supplier, kinds and snapped dates to the URL', async () => {
    const plan = mockPlan({ budget: 50_000_000 });
    plans.set(plan.plan_id, plan);
    rememberPlan(plan.plan_id);
    const query = vi.spyOn(api, 'calendar');
    const { history } = openCalendar();
    const user = userEvent.setup();
    const field = (name: string) => screen.getByRole('combobox', { name });
    const url = () => new URLSearchParams(history.location.search);
    await screen.findByRole('table', { name: 'Procurement weeks' });
    await user.selectOptions(field('Plan'), plan.plan_id);
    await user.selectOptions(
      field('Destination'),
      await within(field('Destination')).findByRole('option', { name: 'Goa' }),
    );
    const supplier = await within(field('Supplier')).findByRole('option', {
      name: 'Goa Hospitality',
    });
    await user.selectOptions(field('Supplier'), supplier);
    await user.click(screen.getByRole('checkbox', { name: 'Markdown' }));
    fireEvent.change(screen.getByLabelText('From week'), {
      target: { value: '2026-12-02' },
    });
    await waitFor(() => expect(url().get('from')).toBe('2026-11-30'));
    fireEvent.change(screen.getByLabelText('To week'), {
      target: { value: '2026-12-20' },
    });
    await waitFor(() => expect(url().get('to')).toBe('2026-12-14'));
    expect(url().get('plan')).toBe(plan.plan_id);
    expect(url().get('destination_id')).toBe('goa');
    expect(url().get('supplier_id')).toBeTruthy();
    expect(url().get('kinds')).toContain('purchase_window');
    expect(url().get('kinds')).not.toContain('markdown');
    await waitFor(() =>
      expect(query).toHaveBeenLastCalledWith(
        expect.objectContaining({
          plan_id: plan.plan_id,
          destination_id: 'goa',
          supplier_id: url().get('supplier_id'),
          from: '2026-11-30',
          to: '2026-12-14',
          kinds: [
            'purchase_window',
            'quote_expiry',
            'release_deadline',
            'event',
            'demand_peak',
          ],
        }),
        expect.any(AbortSignal),
      ),
    );
  });

  it('puts expired and stale items first and renders text and icons for statuses', async () => {
    openCalendar('?destination_id=goa&from=2026-11-09');
    await screen.findByRole('table', { name: 'Procurement weeks' });
    await userEvent.click(screen.getByRole('tab', { name: 'Agenda' }));
    const attention = within(
      screen.getByRole('list', { name: 'Needs attention items' }),
    );
    const rows = attention.getAllByRole('listitem');
    expect(rows[0]).toHaveTextContent('Expired');
    expect(rows[1]).toHaveTextContent('Expired');
    expect(rows[2]).toHaveTextContent('Stale');
    for (const status of [
      'Expired',
      'Stale',
      'Due this week',
      'Upcoming',
      'Projected',
    ]) {
      const badge = screen.getAllByText(status, { exact: true })[0];
      expect(
        badge?.querySelector('svg[aria-hidden="true"]'),
      ).toBeInTheDocument();
    }
    expect(within(rows[0]!).getByRole('link')).toHaveAttribute(
      'href',
      expect.stringMatching(/^\/app\/pricing\?/),
    );
  });

  it('drops a missing bookmarked plan and shows the truncated dataset calendar', async () => {
    const notice = vi.spyOn(toast, 'info');
    rememberPlan('missing-calendar-plan');
    const { history } = openCalendar('?plan=missing-calendar-plan');
    await screen.findByRole('table', { name: 'Procurement weeks' });
    expect(screen.getByText(/Some calendar items are omitted/)).toBeVisible();
    expect(screen.getByText('Timezone Asia/Kolkata')).toBeVisible();
    expect(new URLSearchParams(history.location.search).has('plan')).toBe(
      false,
    );
    expect(screen.getByRole('combobox', { name: 'Plan' })).toHaveValue('');
    expect(usePlanLibrary.getState().entries).toEqual([]);
    expect(notice).toHaveBeenCalledWith(
      'That plan is no longer on the server',
      expect.objectContaining({ id: 'missing-plan' }),
    );
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
  });
});
