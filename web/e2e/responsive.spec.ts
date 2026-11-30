import { expect, test } from '@playwright/test';
import { routes } from './helpers';

for (const width of [360, 768, 1440]) {
  test(`workspace routes fit a ${width}px viewport`, async ({ page }) => {
    test.setTimeout(90_000);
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
        await page.waitForFunction(() => document.fonts.status === 'loaded');
        const widths = await page.evaluate(() => ({
          document: document.documentElement.scrollWidth,
          viewport: window.innerWidth,
        }));
        expect(widths.document, `Page overflow at ${path}`).toBeLessThanOrEqual(
          widths.viewport,
        );
      });
    }
  });
}
