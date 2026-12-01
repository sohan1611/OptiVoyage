import { expect, test } from '@playwright/test';
import { waitForPlan } from './helpers';

test('replaces a missing bookmarked plan with a fresh Command Center plan', async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem(
      'optivoyage-plan-library',
      JSON.stringify([{ id: 'does-not-exist' }]),
    ),
  );
  await page.goto('/app/command-center?plan=does-not-exist');
  const notice = page.getByText('That plan is no longer on the server', {
    exact: true,
  });
  await expect(notice).toHaveCount(1);
  await expect(notice).toBeVisible();
  await waitForPlan(page);
  const replacement = new URL(page.url()).searchParams.get('plan');
  expect(replacement).toBeTruthy();
  expect(replacement).not.toBe('does-not-exist');
  await expect(
    page.getByRole('combobox', { name: 'Selected plan', exact: true }),
  ).toHaveValue(replacement!);
  await expect(page.getByText(/Unknown plan/)).toHaveCount(0);
  await expect(
    page.getByRole('option', { name: 'does-not-exist' }),
  ).toHaveCount(0);
});
