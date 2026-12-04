import { expect, test } from '@playwright/test';

for (const theme of ['light', 'dark'] as const) {
  test.describe(theme, () => {
    test.use({ colorScheme: theme });

    for (const zoom of [1, 2]) {
      test.describe('zoom ' + zoom * 100 + '% equivalent', () => {
        // Browser zoom scales device pixels per CSS pixel and shrinks the layout viewport.
        test.use({
          viewport: { width: 1440 / zoom, height: 1000 / zoom },
          deviceScaleFactor: zoom,
        });
        test('reveals deep-linked headings below the sticky top bar', async ({
          page,
        }) => {
          const routes = [
            [
              '/app/command-center?plan=mock-saved-plan#plan-diagnostics',
              'Why this plan',
            ],
            [
              '/app/demand?plan=mock-saved-plan#demand-drivers',
              'What drives this week?',
            ],
          ] as const;
          for (const [path, name] of routes) {
            await page.goto(path);
            const heading = page.getByRole('heading', { name, exact: true });
            await expect(heading).toBeInViewport();
            await expect
              .poll(async () => {
                const top = await heading.evaluate(
                  (element) => element.getBoundingClientRect().top,
                );
                const bottom = await page
                  .getByRole('banner')
                  .evaluate(
                    (element) => element.getBoundingClientRect().bottom,
                  );
                return top >= bottom;
              })
              .toBe(true);
          }
        });
      });
    }

    for (const width of [1024, 1440, 1920]) {
      test(
        'lays out demand events and legends at ' + width + 'px',
        async ({ page }) => {
          await page.setViewportSize({ width, height: 900 });
          await page.goto('/app/demand');
          const toggle = page.getByRole('checkbox', { name: 'Show events' });
          await expect(toggle).toBeChecked();
          const names = [
            'Item bookings and demand forecast with uncertainty bands',
            'Demand provenance by stay week',
          ];
          for (const name of names) {
            const chart = page.getByRole('img', { name, exact: true });
            const legend = chart.locator('svg text').filter({
              hasText: /^(Observed bookings|Observed net bookings) \(units\)$/,
            });
            const axis = chart
              .locator('svg text')
              .filter({ hasText: /^Demand \(units\)$/ });
            await expect(legend).toBeVisible();
            await expect(axis).toBeVisible();
            expect(
              (await legend.boundingBox())!.y +
                (await legend.boundingBox())!.height,
            ).toBeLessThan((await axis.boundingBox())!.y);
            await expect(
              chart.locator('svg text').filter({ hasText: 'Christmas' }),
            ).toHaveCount(0);
            await expect(
              chart
                .locator('..')
                .getByText(/^Selected range \d{4}-\d{2}-\d{2} to /),
            ).toBeVisible();
            if (width === 1440) {
              // Dotted, full-height bands mark the clusters without labelling the plot.
              await chart.scrollIntoViewIfNeeded();
              const marker = chart
                .locator('svg path[stroke-dasharray="1"]')
                .first();
              await expect(marker).toBeVisible();
              const box = (await marker.boundingBox())!;
              await page.mouse.move(
                box.x + box.width / 2,
                box.y + box.height / 5,
              );
              await expect(
                chart.getByText(/Christmas · 2026-12-25/),
              ).toBeVisible();
              await expect(
                chart.getByText(/New Year · 2026-12-31 to 2027-01-01/),
              ).toBeVisible();
            }
          }
          await toggle.uncheck();
          for (const name of names) {
            await page
              .getByRole('img', { name, exact: true })
              .locator('..')
              .getByRole('button', { name: 'View as table' })
              .click();
          }
          const eventTables = page.getByRole('table', {
            name: 'Forecast events',
          });
          await expect(eventTables).toHaveCount(2);
          for (const table of await eventTables.all()) {
            await expect(
              table.getByRole('row', { name: /Christmas.*2026-12-25/ }),
            ).toBeVisible();
          }
        },
      );
    }

    for (const width of [640, 720, 1280, 1440]) {
      test(
        'keeps the optimization controls in order at ' + width + 'px',
        async ({ page }) => {
          await page.setViewportSize({ width, height: 900 });
          await page.goto('/app/command-center?plan=mock-saved-plan');
          const budget = page.getByRole('textbox', {
            name: /Maximum buy budget/,
          });
          const presets = page
            .getByRole('group', { name: 'Budget presets' })
            .getByRole('button');
          const plan = page.getByRole('combobox', { name: 'Selected plan' });
          const run = page.getByRole('button', { name: 'Run optimization' });
          await expect(run).toHaveCount(1);
          await expect(budget).toHaveValue('₹5,00,00,000');
          await expect(page.getByText('= ₹5.00 Cr')).toBeVisible();
          await budget.focus();
          for (const control of [...(await presets.all()), plan, run]) {
            await page.keyboard.press('Tab');
            await expect(control).toBeFocused();
          }
          expect(
            await page.evaluate(() => document.documentElement.scrollWidth),
          ).toBeLessThanOrEqual(width);
        },
      );
    }
  });
}

test('restores saved planning preferences after a browser reload', async ({
  page,
}) => {
  await page.goto('/app/settings');
  await page
    .getByRole('combobox', { name: 'Risk profile' })
    .selectOption('Risk-averse');
  await page.getByRole('button', { name: 'Save preferences' }).click();
  await page.reload();
  await expect(
    page.getByRole('combobox', { name: 'Risk profile' }),
  ).toHaveValue('Risk-averse');
});
