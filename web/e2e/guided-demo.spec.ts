import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test('takes the guided demo from the landing page through simulated operations', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Try guided demo' }).click();
  const tour = page.getByRole('dialog');
  const steps = [
    ['Welcome to OptiVoyage', 'command-center'],
    ['Review the buying plan', 'command-center'],
    ['Find inventory to shortlist', 'opportunities'],
    ['Balance profit and downside', 'optimizer'],
    ['Stress-test the selected plan', 'risk'],
    ['Advance a simulated week', 'live-ops'],
    ['Continue exploring', 'live-ops'],
  ] as const;

  for (const [index, [title, slug]] of steps.entries()) {
    await test.step(title, async () => {
      await expect(page).toHaveURL(new RegExp('/app/' + slug + '([?]|$)'));
      const heading = tour.getByRole('heading', { name: title });
      await expect(heading).toBeFocused();
      await expect(
        tour.getByText(`Step ${index + 1} of ${steps.length}`),
      ).toBeVisible();
      await expect(
        page.getByRole('button', { name: 'Simulated market' }),
      ).toBeVisible();
      if (index === 1) {
        await expect(tour).toHaveAttribute('data-placement', 'anchored');
        await expect(
          page.locator('[data-guided-demo="plan-summary"]'),
        ).toHaveAttribute('data-guided-demo-highlight', '');
      }
      await tour
        .getByRole('button', {
          name: index === steps.length - 1 ? 'Finish tour' : 'Next',
        })
        .click();
    });
  }

  await expect(tour).toBeHidden();
  await expect(page.getByRole('main')).toBeFocused();
  await page.reload();
  await expect(page.getByRole('main')).toBeVisible();
  await expect(tour).toBeHidden();
  expect(
    await page.evaluate(() =>
      localStorage.getItem('optivoyage-guided-demo-v1'),
    ),
  ).toBe('completed');
});

for (const theme of ['light', 'dark'] as const) {
  test(`the open guided step has no serious or critical accessibility violations in ${theme}`, async ({
    page,
  }) => {
    await page.addInitScript(
      (value) => localStorage.setItem('optivoyage-theme', value),
      theme,
    );
    await page.goto('/app/command-center');
    await expect(
      page.getByRole('complementary', { name: 'Guided demo invitation' }),
    ).toHaveCount(0);
    await page.getByRole('button', { name: 'Try guided demo' }).click();
    const tour = page.getByRole('dialog', { name: 'Welcome to OptiVoyage' });
    await expect(tour).toBeVisible();
    await expect(
      page.getByRole('button', { name: 'Simulated market' }),
    ).toBeVisible();
    await expect(tour).toHaveAttribute('data-placement', 'anchored');
    const result = await new AxeBuilder({ page }).analyze();
    const serious = result.violations.filter(
      ({ impact }) => impact === 'serious' || impact === 'critical',
    );
    expect(
      serious.map(({ id, nodes }) => ({
        id,
        targets: nodes.map(({ target }) => target),
      })),
    ).toEqual([]);
  });
}
