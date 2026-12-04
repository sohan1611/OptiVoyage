import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { navigate, waitForPlan } from './helpers';

test('builds and exports a plan, explores demand and operates the inventory', async ({
  page,
}) => {
  await test.step('Open the console from the landing hero', async () => {
    await page.goto('/');
    const hero = page.getByRole('region', { name: /Inventory decisions/ });
    await expect(hero.getByRole('heading', { level: 1 })).toBeVisible();
    await hero.getByRole('link', { name: 'Open workspace' }).click();
    await waitForPlan(page);
  });

  await test.step('Build a fast plan for a new budget and download CSV', async () => {
    await page
      .getByRole('textbox', { name: 'Maximum buy budget' })
      .fill('2.5 Cr');
    await page
      .getByRole('button', { name: 'Run optimization', exact: true })
      .click();
    await waitForPlan(page);
    await expect(
      page.getByRole('region', { name: 'Planned spend', exact: true }),
    ).toContainText('₹2.50 Cr');
    await expect(
      page.getByText('Fast · Greedy Lagrangian', { exact: true }),
    ).toBeVisible();
    for (const name of [
      'Expected profit',
      'Expected ROI',
      'Expected sell-through',
      'Expected unsold inventory cost',
      'Planned lines',
    ]) {
      await expect(
        page.getByRole('region', { name, exact: true }),
      ).toContainText(/\d/);
    }
    const allocation = page.getByRole('list', {
      name: 'Inventory spend by destination',
    });
    await expect(allocation.getByRole('listitem').first()).toBeVisible();
    const buyPlan = page.locator('#buy-plan');
    const table = buyPlan.getByRole('table', { name: 'Buy plan', exact: true });
    await expect(table.getByRole('row').nth(1)).toBeVisible();
    const downloading = page.waitForEvent('download');
    await buyPlan.getByRole('button', { name: 'Export CSV' }).click();
    const download = await downloading;
    expect(download.suggestedFilename()).toMatch(/^optivoyage-.+\.csv$/);
    expect(await download.failure()).toBeNull();
    const path = await download.path();
    expect(path).not.toBeNull();
    const csv = await readFile(path, 'utf8');
    expect(csv).toContain('"Destination"');
    expect(csv).toContain('Simulated data · small · as of 20 Nov 2026');
    expect(new URL(page.url()).searchParams.get('plan')).toBeTruthy();
    expect(csv.trim().split(/\r?\n/).length).toBeGreaterThan(1);
  });

  await test.step('Open Compare from the buy plan', async () => {
    const selectedPlan = new URL(page.url()).searchParams.get('plan');
    await page
      .locator('#buy-plan')
      .getByRole('link', { name: 'Compare', exact: true })
      .click();
    await expect(
      page.getByRole('heading', { name: 'Compare plans', level: 1 }),
    ).toBeVisible();
    expect(new URL(page.url()).searchParams.get('a')).toBe(selectedPlan);
    await navigate(page, 'Command Center');
    await waitForPlan(page);
    expect(new URL(page.url()).searchParams.get('plan')).toBe(selectedPlan);
  });

  await test.step('Ask the Assistant about the current plan', async () => {
    const trigger = page.getByRole('button', { name: 'Assistant' });
    await trigger.click();
    const panel = page.getByRole('dialog', { name: 'Assistant' });
    await expect(panel.getByRole('textbox', { name: 'Message' })).toBeFocused();
    await panel
      .getByRole('button', { name: 'Which purchases must happen first?' })
      .click();
    await expect(panel.getByText('Earliest purchase deadline')).toBeVisible();
    await expect(
      panel.getByRole('link', { name: 'Open purchase plan' }),
    ).toBeVisible();
    const budget = page.getByRole('textbox', { name: 'Maximum buy budget' });
    await budget.click();
    await expect(budget).toBeFocused();
    await expect(panel).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(panel).toBeHidden();
    await expect(trigger).toBeFocused();
  });

  await test.step('Render the demand heatmap and open an inventory item', async () => {
    await navigate(page, 'Demand Explorer');
    const heatmap = page.getByRole('img', {
      name: 'Destination by travel week demand heatmap',
      exact: true,
    });
    await expect(heatmap).toBeVisible();
    await expect(heatmap.locator('svg')).toBeVisible();
    await page
      .getByRole('group', { name: 'Destinations', exact: true })
      .getByRole('button', { name: 'Dubai', exact: true })
      .click();
    await page
      .getByRole('group', { name: 'Products', exact: true })
      .getByRole('button', {
        name: 'Flight Delhi → DXB · Economy',
        exact: true,
      })
      .click();
    await expect(
      page.getByRole('heading', { name: 'Delhi → DXB · Economy', exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole('img', {
        name: 'Item bookings and demand forecast with uncertainty bands',
        exact: true,
      }),
    ).toBeVisible();
  });

  await test.step('Filter the opportunity list by destination and inventory kind', async () => {
    await navigate(page, 'Opportunities');
    const table = page.getByRole('table', {
      name: 'Opportunities',
      exact: true,
    });
    await expect(table.getByRole('row').nth(1)).toBeVisible();
    await page
      .getByRole('combobox', { name: 'Destination', exact: true })
      .selectOption({ label: 'Dubai' });
    await page.getByRole('radio', { name: 'Hotels', exact: true }).click();
    await expect(table.getByRole('row').nth(1)).toBeVisible();
    await expect
      .poll(async () => {
        const rows = await table.getByRole('row').allTextContents();
        return (
          rows.length > 1 &&
          rows
            .slice(1)
            .every(
              (row) =>
                row.includes('Dubai') &&
                row.includes('Hotel') &&
                !row.includes('Flight block'),
            )
        );
      })
      .toBe(true);
    await page.getByRole('button', { name: 'Reset filters' }).click();
    await expect(
      page.getByRole('combobox', { name: 'Destination', exact: true }),
    ).toHaveValue('');
    await expect(
      table
        .getByRole('cell')
        .filter({ hasText: /Flight/ })
        .first(),
    ).toBeVisible();
  });

  await test.step('Compare supplier scorecards in the selected plan', async () => {
    const plan = new URL(page.url()).searchParams.get('plan');
    await navigate(page, 'Suppliers');
    await page
      .getByRole('combobox', { name: 'Destination' })
      .selectOption({ label: 'Goa' });
    await page
      .getByRole('combobox', { name: 'Inventory kind' })
      .selectOption({ label: 'Hotel rooms' });
    const scorecards = page.getByRole('table', { name: 'Supplier scorecards' });
    await scorecards.getByRole('link', { name: 'Goa Hospitality' }).click();
    const details = page.getByRole('region', { name: 'Goa Hospitality' });
    await expect(details).toContainText('Share of plan spend');
    await expect(
      details.getByRole('region', { name: 'Not modelled' }),
    ).toBeVisible();
    expect(new URL(page.url()).searchParams.get('plan')).toBe(plan);
    await page.keyboard.press('Escape');
    await expect(details).toBeHidden();
  });

  await test.step('Review proof and advance a live session', async () => {
    await navigate(page, 'Proof');
    await page
      .getByRole('button', { name: 'Run backtest', exact: true })
      .click();
    await expect(
      page.getByRole('table', { name: 'Strategy summary' }),
    ).toBeVisible();
    await expect(
      page.getByRole('heading', { name: 'How we test', exact: true }),
    ).toBeVisible();
    const selectedPlan = new URL(page.url()).searchParams.get('plan');
    await navigate(page, 'Live Ops');
    await expect(page.getByRole('combobox', { name: 'Plan' })).toHaveValue(
      selectedPlan!,
    );
    await page
      .getByRole('button', { name: 'Start session', exact: true })
      .click();
    await expect(
      page.getByRole('heading', { name: /Week 1 of / }),
    ).toBeVisible();
    const sold = page.getByRole('region', { name: 'Units sold', exact: true });
    const before = await sold.innerText();
    const events = page.getByRole('list', { name: 'Simulation events' });
    await expect(
      events.getByText('Opening bookings on hand settled.', { exact: true }),
    ).toBeVisible();
    const count = await events.getByRole('listitem').count();
    await page
      .getByRole('button', { name: 'Advance 1 week', exact: true })
      .click();
    await expect(
      page.getByRole('heading', { name: /Week 2 of / }),
    ).toBeVisible();
    await expect(
      page.getByRole('slider', { name: 'Simulation week' }),
    ).toHaveValue('1');
    await expect(sold).not.toHaveText(before);
    await expect(events.getByRole('listitem')).toHaveCount(count + 1);
    await expect(
      events.getByText('Weekly bookings settled.', { exact: true }),
    ).toBeVisible();
    await page.getByRole('tab', { name: 'Ledger' }).click();
    const movements = page.getByRole('table', { name: 'Inventory movements' });
    await expect(
      movements.getByRole('row', { name: /Session totals/ }),
    ).toBeVisible();
    const ledgerDownload = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Download ledger CSV' }).click();
    const ledger = await ledgerDownload;
    expect(ledger.suggestedFilename()).toMatch(/^optivoyage-ledger-.+\.csv$/);
    expect(await ledger.failure()).toBeNull();
  });

  await test.step('Review procurement deadlines and the selected plan’s financials', async () => {
    const plan = new URL(page.url()).searchParams.get('plan');
    await navigate(page, 'Procurement calendar');
    expect(new URL(page.url()).searchParams.get('plan')).toBe(plan);
    await expect(
      page.getByRole('table', { name: 'Procurement weeks' }),
    ).toBeVisible();
    await page.getByRole('tab', { name: 'Agenda' }).click();
    await expect(
      page.getByRole('link', { name: /^Open / }).first(),
    ).toBeVisible();

    await navigate(page, 'Plan financials');
    expect(new URL(page.url()).searchParams.get('plan')).toBe(plan);
    await expect(
      page.getByRole('group', { name: 'Projected financials' }),
    ).toBeVisible();
    await expect(
      page
        .getByRole('table', { name: 'Plan payments' })
        .getByRole('row', { name: /^Total payments/ }),
    ).toBeVisible();
  });

  await test.step('Draft, submit and approve a supplier order with a second role', async () => {
    const selectedPlan = new URL(page.url()).searchParams.get('plan');
    await navigate(page, 'Procurement orders');
    expect(new URL(page.url()).searchParams.get('plan')).toBe(selectedPlan);
    await page
      .getByRole('button', { name: 'Create drafts from selected plan' })
      .click();
    const orders = page.getByRole('table', { name: 'Procurement orders' });
    const requiringApproval = orders
      .getByRole('row')
      .filter({ has: page.getByRole('cell', { name: 'Yes', exact: true }) });
    const link = requiringApproval.first().getByRole('link');
    await expect(link).toBeVisible();
    const supplier = await link.innerText();
    await link.click();
    const detail = page.getByRole('region', { name: supplier });
    await detail.getByRole('button', { name: 'Submit', exact: true }).click();
    await expect(
      detail.getByText('Pending approval', { exact: true }),
    ).toBeVisible();
    await detail
      .getByRole('button', { name: 'Close procurement order' })
      .click();
    await page.getByRole('button', { name: 'Account and appearance' }).click();
    await page
      .getByRole('menuitemradio', { name: 'Approver', exact: true })
      .click();
    await orders.getByRole('link', { name: supplier, exact: true }).click();
    await detail.getByRole('button', { name: 'Approve', exact: true }).click();
    const history = detail.getByRole('region', { name: 'Audit history' });
    await expect(history.getByText('Chain verified')).toBeVisible();
    await expect(history.getByText('Approved', { exact: true })).toBeVisible();
    await expect(
      detail.getByText('Approved', { exact: true }).first(),
    ).toBeVisible();
  });
});
