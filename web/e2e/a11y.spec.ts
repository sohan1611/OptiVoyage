import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { navigate, routes, waitForPlan } from './helpers';

test('switches the palette without transitioning inherited text in reduced motion', async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem('optivoyage-theme', 'light'),
  );
  await page.goto('/app/command-center');
  await waitForPlan(page);
  const title = page.getByRole('heading', { name: 'Command Center', level: 1 });
  await expect(title).toHaveCSS('transition-property', 'none');
  await page.getByRole('button', { name: 'Account and appearance' }).click();
  await page.getByRole('menuitemradio', { name: 'Dark' }).click();
  await expect(title).toHaveCSS('color', 'rgb(241, 235, 226)');
  await expect(page.locator('body')).toHaveCSS(
    'background-color',
    'rgb(33, 31, 29)',
  );
});

for (const theme of ['light', 'dark'] as const) {
  for (const [route] of routes) {
    test(`no serious or critical accessibility violations on ${route} in ${theme}`, async ({
      page,
    }) => {
      await page.addInitScript((value) => {
        localStorage.setItem('optivoyage-theme', value);
      }, theme);
      if (route === '/app/financials') {
        await page.goto('/app/command-center');
        await waitForPlan(page);
        await navigate(page, 'Plan financials');
        await expect(
          page.getByRole('group', { name: 'Projected financials' }),
        ).toBeVisible();
      } else {
        await page.goto(route);
      }
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      if (route === '/app/command-center') await waitForPlan(page);
      await expect(page.getByRole('status', { name: /^Loading / })).toHaveCount(
        0,
      );
      if (route === '/app/model-lab') {
        await expect(
          page.getByRole('heading', { name: 'Demand still to come', level: 2 }),
        ).toBeVisible();
      }
      if (route === '/app/calendar') {
        await expect(
          page.getByRole('table', { name: 'Procurement weeks' }),
        ).toBeVisible();
        await page.getByRole('tab', { name: 'Agenda' }).click();
      }
      await expect
        .poll(() =>
          page.evaluate(() => document.documentElement.style.colorScheme),
        )
        .toBe(theme);
      await page.evaluate(() => document.fonts.ready.then(() => undefined));
      const results = await new AxeBuilder({ page }).analyze();
      const violations = results.violations.filter(
        ({ impact }) => impact === 'serious' || impact === 'critical',
      );
      const details = violations.map(({ id, impact, nodes }) => ({
        id,
        impact,
        targets: nodes.map(({ target, failureSummary }) => ({
          target,
          failureSummary,
        })),
      }));
      expect(violations, JSON.stringify(details, null, 2)).toEqual([]);
    });
  }
}
