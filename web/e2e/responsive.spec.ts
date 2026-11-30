import { expect, test, type Page } from '@playwright/test';
import { routes } from './helpers';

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
        await page.goto(path);
        await expect(
          page.getByRole('heading', { level: 1, name: heading }),
        ).toBeVisible();
        await expect(
          page.getByRole('status', { name: /^Loading / }),
        ).toHaveCount(0);
        await checkWidth(page, path);

        if (path === '/app/demand') {
          await openChartTable(page, 'Demand provenance by stay week');
          await openChartTable(
            page,
            'Booking pickup and comparable historical average',
          );
          await checkWidth(page, path + ' chart tables');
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
          await table.getByRole('link').first().click();
          await expect(page.getByRole('dialog')).toContainText('Not modelled');
          await checkWidth(page, path + ' detail sheet');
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
