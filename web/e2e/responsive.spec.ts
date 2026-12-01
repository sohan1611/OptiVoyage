import { expect, test, type Page } from '@playwright/test';
import { routes, waitForPlan } from './helpers';

async function checkWidth(page: Page, label: string) {
  await page.waitForFunction(() => document.fonts.status === 'loaded');
  const widths = await page.evaluate(() => ({
    document: document.documentElement.scrollWidth,
    viewport: window.innerWidth,
  }));
  expect(widths.document, 'Page overflow at ' + label).toBeLessThanOrEqual(
    widths.viewport,
  );
}

async function openChartTable(page: Page, name: string | RegExp) {
  const chart = page.getByRole('img', { name, exact: true });
  await expect(chart).toBeVisible();
  await chart
    .locator('..')
    .getByRole('button', { name: 'View as table' })
    .click();
  const table = page.getByRole('table', { name });
  await expect(table).toBeVisible();
}

for (const width of [360, 768, 1440]) {
  test(`workspace routes fit a ${width}px viewport`, async ({ page }) => {
    test.setTimeout(110_000);
    await page.setViewportSize({ width, height: 780 });
    for (const [path, heading] of routes.filter(([path]) =>
      path.startsWith('/app/'),
    )) {
      await test.step(path, async () => {
        if (path === '/app/orders' || path === '/app/financials') {
          await page.goto('/app/command-center');
          await waitForPlan(page);
          await page.keyboard.press('Control+k');
          const switcher = page.getByRole('dialog', { name: 'Switch page' });
          await switcher
            .getByRole('combobox')
            .fill(
              path === '/app/orders' ? 'Procurement orders' : 'Plan financials',
            );
          await page.keyboard.press('Enter');
          await expect(switcher).toBeHidden();
        } else {
          await page.goto(path);
        }
        await expect(
          page.getByRole('heading', { level: 1, name: heading }),
        ).toBeVisible();
        await expect(
          page.getByRole('status', { name: /^Loading / }),
        ).toHaveCount(0);
        await checkWidth(page, path);

        if (path === '/app/command-center') {
          await page.getByRole('button', { name: 'Try guided demo' }).click();
          const tour = page.getByRole('dialog', {
            name: 'Welcome to OptiVoyage',
          });
          await expect(tour).toBeVisible();
          await expect(tour).toHaveAttribute('data-placement', 'anchored');
          await checkWidth(page, path + ' guided demo');
          await tour.getByRole('button', { name: 'Skip tour' }).click();
          await expect(tour).toBeHidden();
        }

        if (path === '/app/demand') {
          await openChartTable(page, 'Demand provenance by stay week');
          await openChartTable(
            page,
            'Booking pickup and comparable historical average',
          );
          await checkWidth(page, path + ' chart tables');
        }
        if (path === '/app/model-lab') {
          const remainingDemand = page.getByRole('region', {
            name: 'Demand still to come',
          });
          await expect(
            remainingDemand.getByRole('heading', {
              name: 'Demand still to come',
              level: 2,
            }),
          ).toBeVisible();
          await expect(
            remainingDemand.getByRole('table', {
              name: 'Remaining demand by decision lead',
            }),
          ).toBeVisible();
          await openChartTable(
            page,
            'Remaining-demand nominal versus empirical calibration',
          );
          await expect(
            remainingDemand
              .getByRole('table', {
                name: 'Remaining-demand nominal versus empirical calibration data',
              })
              .getByRole('cell', { name: '4.3%', exact: true }),
          ).toBeVisible();
          await checkWidth(page, path + ' remaining-demand calibration table');
        }
        if (path === '/app/pricing') {
          await openChartTable(
            page,
            /Expected profit and expected demand versus selling price/,
          );
          await openChartTable(page, /Expected unit cost and availability/);
          await checkWidth(page, path + ' chart tables');
        }
        if (path === '/app/suppliers') {
          const table = page.getByRole('table', {
            name: 'Supplier scorecards',
          });
          await expect(table).toBeVisible();
          await checkWidth(page, path + ' scorecards');
          const link = table.getByRole('link').first();
          const supplier = await link.innerText();
          await link.click();
          const detail = page.getByRole(width >= 1024 ? 'region' : 'dialog', {
            name: supplier,
            exact: true,
          });
          await expect(detail).toContainText('Not modelled');
          await checkWidth(page, path + ' supplier detail');
        }
        if (path === '/app/orders') {
          await page
            .getByRole('button', { name: 'Create drafts from selected plan' })
            .click();
          const orders = page.getByRole('table', {
            name: 'Procurement orders',
          });
          await expect(orders).toBeVisible();
          await checkWidth(page, path + ' order list');
          const order = orders.getByRole('link').first();
          const supplier = await order.innerText();
          await order.click();
          const detail = page.getByRole(width >= 1024 ? 'region' : 'dialog', {
            name: supplier,
            exact: true,
          });
          await expect(
            detail.getByRole('table', { name: 'Procurement order lines' }),
          ).toBeVisible();
          await checkWidth(page, path + ' order detail');
        }
        if (path === '/app/calendar') {
          await expect(
            page.getByRole('table', { name: 'Procurement weeks' }),
          ).toBeVisible();
          await checkWidth(page, path + ' week grid');
          await page.getByRole('tab', { name: 'Agenda' }).click();
          await expect(
            page.getByRole('tabpanel', { name: 'Agenda' }),
          ).toBeVisible();
          await checkWidth(page, path + ' agenda');
        }
        if (path === '/app/financials') {
          await expect(
            page.getByRole('table', { name: 'Plan payments' }),
          ).toBeVisible();
          await openChartTable(page, 'Projected weekly cash flow');
          await checkWidth(page, path + ' payments and cash flow');
        }
        if (path === '/app/live-ops') {
          await page.getByRole('button', { name: 'Start session' }).click();
          await page.getByRole('tab', { name: 'Ledger' }).click();
          await expect(
            page.getByRole('table', { name: 'Inventory movements' }),
          ).toBeVisible();
          await checkWidth(page, path + ' ledger');
        }
      });
    }
  });
}
