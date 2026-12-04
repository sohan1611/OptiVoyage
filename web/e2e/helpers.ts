import { expect, type Page } from '@playwright/test';

export const routes = [
  ['/', /Inventory decisions,\s*with conviction\./],
  ['/app/command-center', 'Command Center'],
  ['/app/opportunities', 'Opportunities'],
  ['/app/optimizer', 'Optimizer Studio'],
  ['/app/compare', 'Compare plans'],
  ['/app/demand', 'Demand Explorer'],
  ['/app/suppliers', 'Suppliers'],
  ['/app/model-lab', 'Model Lab'],
  ['/app/risk', 'Risk Lab'],
  ['/app/pricing', 'Pricing & Timing'],
  ['/app/live-ops', 'Live Ops'],
  ['/app/orders', 'Procurement orders'],
  ['/app/calendar', 'Procurement calendar'],
  ['/app/financials', 'Plan financials'],
  ['/app/proof', 'Proof'],
  ['/app/data-sources', 'Data sources'],
  ['/app/settings', 'Settings'],
] as const;

export async function waitForPlan(page: Page) {
  await expect(
    page.getByRole('heading', { name: 'Command Center', exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Run optimization', exact: true }),
  ).toBeEnabled();
  await expect(
    page.getByRole('table', { name: 'Buy plan', exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole('region', { name: 'Planned spend', exact: true }),
  ).toContainText('of');
}

export async function navigate(page: Page, name: string) {
  const navigation = page.getByRole('navigation', { name: 'Main navigation' });
  await expect(navigation).toBeVisible();
  await navigation.getByRole('link', { name, exact: true }).click();
  await expect(
    page.getByRole('heading', { name, exact: true, level: 1 }),
  ).toBeVisible();
}

export async function expectNoHorizontalScroll(page: Page) {
  await expect
    .poll(() =>
      page.evaluate(() => ({
        content: document.documentElement.scrollWidth,
        viewport: document.documentElement.clientWidth,
      })),
    )
    .toEqual({ content: 375, viewport: 375 });
}
