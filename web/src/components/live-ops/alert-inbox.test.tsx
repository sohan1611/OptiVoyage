import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { SimAlert } from '@/api/types';
import { AlertInbox } from './alert-inbox';

const currentWeek = '2026-12-07';
const nextWeek = '2026-12-14';
const low: SimAlert = {
  alert_id: 'low',
  product_id: 'one',
  product_name: 'Early travel',
  week: currentWeek,
  travel_week: '2027-01-04',
  severity: 'warning',
  kind: 'pickup_lag',
  message: 'Bookings slowed.',
  recommended_action: 'reprice',
  expected_impact: 100,
  status: 'open',
  exposure: 800,
  weeks_to_travel: 3,
  priority: 200,
  repeats: 2,
};
const high: SimAlert = {
  ...low,
  alert_id: 'high',
  product_name: 'High impact',
  travel_week: '2027-01-11',
  severity: 'critical',
  expected_impact: 500,
  exposure: 2500,
  weeks_to_travel: 4,
  priority: 500,
  repeats: 0,
};
const handled: SimAlert = {
  ...high,
  alert_id: 'handled',
  product_name: 'Reviewed',
  status: 'dismissed',
};
const alerts = [low, high, handled];
const props = {
  sessionId: 'session-one',
  week: currentWeek,
  alerts,
  error: null,
  retry: vi.fn(),
  busy: false,
  preview: undefined,
  onPreview: vi.fn(),
  onCancelPreview: vi.fn(),
  respond: vi.fn(),
  onPickup: vi.fn(),
};

function visibleAlertIds() {
  return within(screen.getByRole('list', { name: 'Alerts' }))
    .getAllByRole('listitem')
    .map((item) => item.dataset.alertId);
}

describe('Alert inbox', () => {
  it('defaults to priority and keeps impact, travel week and inbox filters available', async () => {
    render(
      <AlertInbox
        {...props}
        alerts={[{ ...low, exposure: 3000, priority: 750 }, high, handled]}
      />,
    );
    expect(visibleAlertIds()).toEqual(['low', 'high']);
    const lowRow = within(
      screen.getByRole('heading', { name: /Early travel/ }).closest('li')!,
    );
    expect(lowRow.getByText('×2')).toBeVisible();
    expect(lowRow.getByText('₹3,000')).toBeVisible();
    expect(lowRow.getByText('3', { exact: true })).toBeVisible();
    await userEvent.hover(
      lowRow.getByRole('button', { name: '2 earlier occurrences' }),
    );
    expect(await screen.findByRole('tooltip')).toHaveTextContent(
      'Earlier open occurrences',
    );
    const sort = screen.getByRole('combobox', { name: 'Sort alerts' });
    await userEvent.selectOptions(sort, 'impact');
    expect(visibleAlertIds()).toEqual(['high', 'low']);
    await userEvent.selectOptions(sort, 'week');
    expect(visibleAlertIds()).toEqual(['low', 'high']);
    const input = screen.getByRole('spinbutton', {
      name: /Price multiplier for High impact/,
    });
    await userEvent.clear(input);
    await userEvent.type(input, '0.8');
    const severity = screen.getByRole('combobox', { name: 'Severity' });
    await userEvent.selectOptions(severity, 'warning');
    expect(visibleAlertIds()).toEqual(['low']);
    await userEvent.selectOptions(severity, 'critical');
    expect(visibleAlertIds()).toEqual(['high']);
    expect(
      screen.getByRole('spinbutton', {
        name: /Price multiplier for High impact/,
      }),
    ).toHaveValue(0.8);
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Alert status' }),
      'handled',
    );
    expect(visibleAlertIds()).toEqual(['handled']);
    expect(
      screen.queryByRole('button', { name: /^Preview/ }),
    ).not.toBeInTheDocument();
  });

  it('snoozes by alert and session, restores on reload, and clears when the simulated week advances', async () => {
    const view = render(<AlertInbox {...props} />);
    const [first] = within(
      screen.getByRole('list', { name: 'Alerts' }),
    ).getAllByRole('listitem');
    const snooze = within(first!).getByRole('button', {
      name: 'Snooze until next week',
    });
    snooze.focus();
    await userEvent.keyboard('{Enter}');
    expect(
      screen.getByRole('combobox', { name: 'Alert status' }),
    ).toHaveFocus();
    expect(visibleAlertIds()).toEqual(['low']);
    expect(screen.getByRole('status')).toHaveTextContent(
      '1 snoozed until next week',
    );
    view.unmount();

    const other = render(<AlertInbox {...props} sessionId="other-session" />);
    expect(visibleAlertIds()).toEqual(['high', 'low']);
    other.unmount();

    const restored = render(<AlertInbox {...props} />);
    expect(visibleAlertIds()).toEqual(['low']);
    restored.rerender(<AlertInbox {...props} week={nextWeek} />);
    expect(visibleAlertIds()).toEqual(['high', 'low']);
    expect(
      sessionStorage.getItem('optivoyage-alert-snoozes:session-one'),
    ).toBeNull();
  });
});
