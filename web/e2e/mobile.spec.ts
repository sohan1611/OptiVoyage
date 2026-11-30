import { expect, test } from '@playwright/test';
import { expectNoHorizontalScroll, waitForPlan } from './helpers';

test.use({ viewport: { width: 375, height: 812 } });

test('landing fits mobile and its navigation opens the console', async ({
  page,
}) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  await expectNoHorizontalScroll(page);
  const navigation = page.getByRole('navigation', {
    name: 'Landing navigation',
  });
  for (const name of [
    'Problem',
    'Decisions',
    'How it works',
    'Proof',
    'Team',
  ]) {
    await expect(
      navigation.getByRole('link', { name, exact: true }),
    ).toBeInViewport();
  }
  await page
    .getByRole('banner')
    .getByRole('link', { name: 'Open workspace' })
    .click();
  await waitForPlan(page);
});

test('Command Center fits mobile and primary navigation is reachable', async ({
  page,
}) => {
  await page.goto('/app/command-center');
  await waitForPlan(page);
  await expectNoHorizontalScroll(page);
  const trigger = page.getByRole('button', {
    name: 'Open navigation',
    exact: true,
  });
  await expect(trigger).toBeInViewport();
  await trigger.click();
  const drawer = page.getByRole('dialog', { name: 'Console navigation' });
  const navigation = drawer.getByRole('navigation', { name: 'All pages' });
  await expect(
    navigation.getByRole('link', { name: 'Command Center', exact: true }),
  ).toBeInViewport();
  const demand = navigation.getByRole('link', {
    name: 'Demand Explorer',
    exact: true,
  });
  await expect(demand).toBeInViewport();
  await demand.click();
  await expect(drawer).not.toBeVisible();
  await expect(
    page.getByRole('heading', {
      name: 'Demand Explorer',
      exact: true,
      level: 1,
    }),
  ).toBeVisible();
});
