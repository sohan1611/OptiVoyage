import { expect, test } from '@playwright/test';
import { routes } from './helpers';

const plan = 'mock-saved-plan';
const consoleRoutes = [...routes, ['/app/users', 'Users & access']] as const;

for (const theme of ['light', 'dark'] as const) {
  for (const [path, heading] of consoleRoutes) {
    test(
      theme + ' · ' + path + ' loads and reloads without browser errors',
      async ({ page }) => {
        const errors: string[] = [];
        page.on('console', (message) => {
          if (message.type() === 'error') errors.push(message.text());
        });
        page.on('pageerror', (error) => errors.push(error.message));
        await page.addInitScript((theme) => {
          localStorage.setItem('optivoyage-theme', theme);
          localStorage.setItem('optivoyage-demo-role', 'admin');
        }, theme);
        const url = path === '/' ? path : path + '?plan=' + plan;
        const check = async () => {
          await expect(
            page.getByRole('heading', { level: 1, name: heading }),
          ).toBeVisible();
          await expect(
            page.getByRole('status', { name: /^Loading / }),
          ).toHaveCount(0);
          await expect(page.getByRole('alert')).toHaveCount(0);
          if (path !== '/')
            await expect(page).toHaveURL(new RegExp('plan=' + plan));
          if (path === '/app/command-center') {
            await expect(
              page.getByRole('table', { name: 'Buy plan', exact: true }),
            ).toBeVisible();
          }
          await page.evaluate(() => document.fonts.ready.then(() => undefined));
          expect(errors).toEqual([]);
        };
        await page.goto(url);
        await check();
        await page.reload();
        await check();
      },
    );
  }

  test(theme + ' · history retains the saved plan', async ({ page }) => {
    await page.addInitScript(
      (theme) => localStorage.setItem('optivoyage-theme', theme),
      theme,
    );
    await page.goto('/app/command-center?plan=' + plan);
    const nav = page.getByRole('navigation', { name: 'Main navigation' });
    await nav.getByRole('link', { name: 'Risk Lab' }).click();
    await expect(page).toHaveURL('/app/risk?plan=' + plan);
    await nav.getByRole('link', { name: 'Pricing & Timing' }).click();
    await expect(page).toHaveURL('/app/pricing?plan=' + plan);
    await page.goBack();
    await expect(page).toHaveURL('/app/risk?plan=' + plan);
    await page.goForward();
    await expect(page).toHaveURL('/app/pricing?plan=' + plan);
  });
}
