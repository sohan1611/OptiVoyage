import { expect, test } from '@playwright/test';
import { routes } from './helpers';

for (const [path, heading] of routes) {
  test(`no browser errors on ${path}`, async ({ page }) => {
    const errors: string[] = [];
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    page.on('pageerror', (error) => errors.push(error.message));
    await page.goto(path);
    await expect(
      page.getByRole('heading', { level: 1, name: heading }),
    ).toBeVisible();
    // A heading can appear before the route's queries and lazy charts finish.
    await expect(page.getByRole('status', { name: /^Loading / })).toHaveCount(
      0,
    );
    await expect(page.getByRole('alert')).toHaveCount(0);
    if (path === '/app/command-center') {
      await expect(
        page.getByRole('table', { name: 'Buy plan', exact: true }),
      ).toBeVisible();
    }
    await page.evaluate(() => document.fonts.ready.then(() => undefined));
    expect(errors, `Browser errors on ${path}`).toEqual([]);
  });
}
