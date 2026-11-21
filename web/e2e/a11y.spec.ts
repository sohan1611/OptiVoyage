import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { waitForPlan } from './helpers';

for (const theme of ['light', 'dark'] as const) {
  for (const route of ['/', '/app/command-center']) {
    test(`no serious or critical accessibility violations on ${route} in ${theme}`, async ({
      page,
    }) => {
      await page.addInitScript((value) => {
        localStorage.setItem('optivoyage-theme', value);
      }, theme);
      await page.goto(route);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      if (route === '/app/command-center') await waitForPlan(page);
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
