import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';
import { toast } from 'sonner';
import { api } from '@/api/client';
import * as csv from '@/lib/csv';
import { meta, mockPlan } from '@/mocks/fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import {
  planLibraryKey,
  planLibraryLimit,
  readPlanLibrary,
  rememberPlan,
  usePlanLibrary,
} from '@/lib/plan-library';
import { renderWorkspace } from '@/test/render-workspace';
import Compare from './compare';

function openCompare(search = '') {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity } },
  });
  return renderWorkspace('/app/compare', Compare, cache, search);
}

describe('Compare plans', () => {
  it('opens a comparison URL, shows changes, persists labels, and exports the selected pair', async () => {
    const a = mockPlan({ budget: 25_000_000, mode: 'fast' });
    const b = mockPlan({ budget: 50_000_000, mode: 'exact' });
    plans.set(a.plan_id, a);
    plans.set(b.plan_id, b);
    const get = vi.spyOn(api, 'plan');
    const download = vi
      .spyOn(csv, 'downloadCsv')
      .mockImplementation(() => undefined);
    openCompare(`?a=${a.plan_id}&b=${b.plan_id}`);
    const settings = await screen.findByRole('table', {
      name: 'Request settings',
    });
    expect(
      within(settings).getByRole('row', { name: /Maximum budget/ }),
    ).toHaveTextContent('Different');
    expect(
      screen.getByText('These plans use different planning modes.'),
    ).toBeVisible();
    expect(
      screen.getByRole('table', { name: 'Buy line differences' }),
    ).toHaveTextContent('Total line spend');
    expect(get.mock.calls.map(([id]) => id)).toEqual(
      expect.arrayContaining([a.plan_id, b.plan_id]),
    );
    const library = within(
      screen.getByRole('region', { name: 'Plan library' }),
    );
    const label = await library.findByRole('heading', {
      name: /Plan · ₹2.50 Cr/,
    });
    const row = within(label.closest('li')!);
    const input = row.getByRole('textbox', { name: 'Plan name' });
    await userEvent.type(input, 'Smaller budget');
    await userEvent.click(row.getByRole('button', { name: 'Save name' }));
    expect(
      row.getByRole('heading', { name: /^Smaller budget ·/ }),
    ).toBeVisible();
    expect(readPlanLibrary()).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          id: a.plan_id,
          label: 'Smaller budget',
          summary: expect.objectContaining({ budget: 25_000_000 }) as unknown,
        }),
      ]),
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Download comparison (CSV)' }),
    );
    expect(download).toHaveBeenCalledWith(
      'optivoyage-comparison.csv',
      expect.stringContaining(`"Plan A","${a.plan_id}"`),
    );
  });

  it('checks saved IDs with GET and forgets expired entries without manual removal', async () => {
    const valid = mockPlan({ budget: 25_000_000 });
    plans.set(valid.plan_id, valid);
    rememberPlan(valid.plan_id, meta.dataset);
    rememberPlan('expired-plan');
    // Simulate a reload with only browser storage available.
    usePlanLibrary.setState({ entries: readPlanLibrary() });
    const get = vi.spyOn(api, 'plan');
    const notice = vi.spyOn(toast, 'info');
    openCompare();
    const library = within(
      await screen.findByRole('region', { name: 'Plan library' }),
    );
    await waitFor(() =>
      expect(notice).toHaveBeenCalledWith(
        'That plan is no longer on the server',
        expect.objectContaining({ id: 'missing-plan' }),
      ),
    );
    expect(library.queryByText('expired-plan')).not.toBeInTheDocument();
    expect(get).toHaveBeenCalledWith('expired-plan', expect.any(AbortSignal));
    expect(get).toHaveBeenCalledWith(valid.plan_id, expect.any(AbortSignal));
    expect(readPlanLibrary().map((entry) => entry.id)).toEqual([valid.plan_id]);
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Plan A' }),
      valid.plan_id,
    );
    expect(
      await screen.findByRole('link', { name: 'Open Plan A' }),
    ).toHaveAttribute('href', '/app/command-center?plan=' + valid.plan_id);
  });

  it('replaces an expired Plan A in the URL without clearing Plan B', async () => {
    const valid = mockPlan({ budget: 25_000_000 });
    plans.set(valid.plan_id, valid);
    rememberPlan('expired-comparison');
    const { history } = openCompare(`?a=expired-comparison&b=${valid.plan_id}`);
    expect(
      await screen.findByRole('link', { name: 'Open Plan B' }),
    ).toBeVisible();
    await waitFor(() =>
      expect(new URLSearchParams(history.location.search).has('a')).toBe(false),
    );
    expect(new URLSearchParams(history.location.search).get('b')).toBe(
      valid.plan_id,
    );
    expect(screen.getByRole('combobox', { name: 'Plan A' })).toHaveValue('');
    expect(screen.getByRole('combobox', { name: 'Plan B' })).toHaveValue(
      valid.plan_id,
    );
    expect(
      screen.queryByRole('option', { name: 'expired-comparison' }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Unknown plan/)).not.toBeInTheDocument();
    expect(readPlanLibrary().map(({ id }) => id)).toEqual([valid.plan_id]);
  });

  it('caps newest-first storage and tolerates malformed or blocked storage', () => {
    for (let index = 0; index <= planLibraryLimit; index++)
      rememberPlan('plan-' + index);
    expect(readPlanLibrary()).toHaveLength(planLibraryLimit);
    expect(readPlanLibrary()[0]?.id).toBe('plan-' + planLibraryLimit);
    expect(readPlanLibrary().some((entry) => entry.id === 'plan-0')).toBe(
      false,
    );
    localStorage.setItem(planLibraryKey, '{');
    expect(readPlanLibrary()).toEqual([]);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    rememberPlan('in-memory');
    expect(usePlanLibrary.getState().entries[0]?.id).toBe('in-memory');
  });
});
