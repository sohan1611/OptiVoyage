import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { formatINR } from '@/lib/format';
import { newPlanDefaults } from '@/lib/planning-preferences';
import Settings from './settings';

function openSettings() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <Settings />
    </QueryClientProvider>,
  );
}

describe('Settings', () => {
  it('disallows invalid values, stores defaults, uses raw INR, and confirms reset', async () => {
    const user = userEvent.setup();
    const view = openSettings();
    const budget = screen.getByRole('textbox', { name: /Default budget/ });
    const cap = screen.getByRole('spinbutton', {
      name: /Maximum share per supplier/,
    });
    const save = screen.getByRole('button', { name: 'Save preferences' });

    fireEvent.change(budget, { target: { value: 'Infinity' } });
    expect(budget).toHaveAttribute('aria-invalid', 'true');
    expect(save).toBeDisabled();
    fireEvent.change(budget, { target: { value: '2.5 Cr' } });
    fireEvent.change(cap, { target: { value: '101' } });
    expect(cap).toHaveAttribute('aria-invalid', 'true');
    expect(save).toBeDisabled();
    fireEvent.change(cap, { target: { value: '31.5' } });
    await user.selectOptions(
      screen.getByRole('combobox', { name: 'Risk profile' }),
      'Risk-averse',
    );
    await user.selectOptions(
      screen.getByRole('combobox', { name: 'Number display' }),
      'raw',
    );
    await user.click(save);
    expect(
      JSON.parse(localStorage.getItem('optivoyage-planning-preferences')!),
    ).toMatchObject({
      budget: 25_000_000,
      risk_profile: 'Risk-averse',
      max_supplier_share: 0.315,
      number_display: 'raw',
    });
    expect(newPlanDefaults(50_000_000)).toMatchObject({
      budget: 25_000_000,
      risk_aversion: 1,
      max_supplier_share: 0.315,
    });
    expect(formatINR(25_000_000)).toBe('₹2,50,00,000');
    view.unmount();

    openSettings();
    expect(screen.getByRole('combobox', { name: 'Risk profile' })).toHaveValue(
      'Risk-averse',
    );
    await user.click(screen.getByRole('button', { name: 'Reset preferences' }));
    const confirmation = screen.getByRole('dialog', {
      name: 'Reset planning preferences?',
    });
    expect(formatINR(25_000_000)).toBe('₹2,50,00,000');
    await user.click(
      within(confirmation).getByRole('button', { name: 'Reset to defaults' }),
    );
    expect(formatINR(25_000_000)).toBe('₹2.50 Cr');
    expect(newPlanDefaults(50_000_000).budget).toBe(50_000_000);
  });
  it('shows web and API build details in System status', async () => {
    openSettings();
    const status = await screen.findByRole('region', { name: 'System status' });
    expect(await within(status).findByText('1.0.0')).toBeInTheDocument();
    expect(within(status).getByText('Web build')).toBeInTheDocument();
    expect(within(status).getAllByText('local build').length).toBeGreaterThan(
      0,
    );
    expect(within(status).getByText('normal')).toBeInTheDocument();
  });
});
