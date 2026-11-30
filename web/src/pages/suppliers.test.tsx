import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router';
import { describe, expect, it } from 'vitest';
import { createAppRouter } from '@/app/router';
import { Providers } from '@/app/providers';
import { mockPlan } from '@/mocks/fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import { formatNumber, formatPct } from '@/lib/format';

async function openSuppliers(path: string) {
  const router = createAppRouter(
    createMemoryHistory({ initialEntries: [path] }),
  );
  await router.load();
  render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  );
  return router;
}

describe('Suppliers', () => {
  it('filters and sorts scorecards, follows the selected plan and exposes missing-data reasons in the sheet', async () => {
    const plan = mockPlan({ budget: 50_000_000 });
    plans.set(plan.plan_id, plan);
    const router = await openSuppliers('/app/suppliers?plan=' + plan.plan_id);
    const table = await screen.findByRole('table', {
      name: 'Supplier scorecards',
    });
    const sort = within(table).getByRole('columnheader', { name: 'Supplier' });
    expect(sort).toHaveAttribute('aria-sort', 'ascending');
    const first = within(table).getAllByRole('rowheader')[0]?.textContent;
    await userEvent.click(within(sort).getByRole('button'));
    expect(sort).toHaveAttribute('aria-sort', 'descending');
    expect(within(table).getAllByRole('rowheader').at(-1)?.textContent).toBe(
      first,
    );
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Destination' }),
      'goa',
    );
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Inventory kind' }),
      'hotel_room',
    );
    const link = await screen.findByRole('link', { name: 'Goa Hospitality' });
    await waitFor(() =>
      expect(
        within(
          screen.getByRole('table', { name: 'Supplier scorecards' }),
        ).getAllByRole('rowheader'),
      ).toHaveLength(1),
    );
    const lines = plan.lines.filter(
      (line) => line.supplier_name === 'Goa Hospitality',
    );
    const spend = lines.reduce((sum, line) => sum + line.spend, 0);
    const share = formatPct(spend / plan.metrics.spend);
    const row = screen.getByRole('row', { name: /Goa Hospitality/ });
    expect(within(row).getByRole('cell', { name: share })).toBeInTheDocument();
    await userEvent.click(link);
    const detail = await screen.findByRole('dialog', {
      name: 'Goa Hospitality',
    });
    expect(router.state.location.search.plan).toBe(plan.plan_id);
    expect(
      within(detail).getAllByText(
        'Supplier reliability was not observed in this dataset.',
      ),
    ).toHaveLength(2);
    expect(
      within(detail).getByRole('region', { name: 'Not modelled' }),
    ).toHaveTextContent('Payment schedule');
    expect(
      within(detail).getByText('Share of plan spend').nextElementSibling,
    ).toHaveTextContent(share);
    expect(
      within(detail).getByText('Plan lines').nextElementSibling,
    ).toHaveTextContent(formatNumber(lines.length));
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(link).toHaveFocus());
  });

  it('opens a supplier detail directly from an opportunity and keeps the selected plan', async () => {
    const plan = mockPlan({ budget: 25_000_000 });
    plans.set(plan.plan_id, plan);
    const router = await openSuppliers(
      '/app/opportunities?plan=' + plan.plan_id,
    );
    const table = await screen.findByRole('table', { name: 'Opportunities' });
    const link = within(table).getAllByRole('link')[0]!;
    const supplier = link.textContent;
    await userEvent.click(link);
    expect(await screen.findByRole('dialog', { name: supplier })).toBeVisible();
    expect(router.state.location.search).toMatchObject({
      plan: plan.plan_id,
      supplier: expect.any(String) as string,
    });
  });
});
