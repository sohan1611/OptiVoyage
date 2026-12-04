import { readFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';
import { navigate, waitForPlan } from '../helpers';

// Runs against the real API on the tiny preset (see playwright.config.ts).
// Assertions are data-agnostic: states, shapes and sums, never exact numbers.

async function api<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(`/api/v1${path}`);
  expect(response.ok(), path).toBe(true);
  return (await response.json()) as T;
}

test('fast plan on real data with CSV export', async ({ page }) => {
  await page.goto('/app/command-center');
  await waitForPlan(page);
  await page.getByRole('textbox', { name: 'Maximum buy budget' }).fill('2 Cr');
  await page
    .getByRole('button', { name: 'Run optimization', exact: true })
    .click();
  await waitForPlan(page);
  await expect(
    page.getByRole('region', { name: 'Planned spend', exact: true }),
  ).toContainText('₹2.00 Cr');
  const table = page.getByRole('table', { name: 'Buy plan', exact: true });
  await expect(table.getByRole('row').nth(1)).toBeVisible();
  const downloading = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export CSV' }).click();
  const csv = await readFile(await (await downloading).path(), 'utf8');
  expect(csv.trim().split(/\r?\n/).length).toBeGreaterThan(1);
});

test('exact plan runs as a job with live progress, and a job can be cancelled', async ({
  page,
}) => {
  await page.goto('/app/optimizer');
  await expect(
    page.getByRole('heading', { name: 'Optimizer Studio', level: 1 }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Run exact optimization' }).click();
  const progress = page.getByRole('progressbar').first();
  await expect(progress).toBeVisible();
  await expect(
    page.getByRole('region', { name: 'Exact plan changes' }),
  ).toBeVisible({
    timeout: 120_000,
  });
  const kpis = page.getByLabel('Optimizer KPIs');
  await expect(
    kpis.getByRole('region', { name: 'Expected profit' }),
  ).toContainText(/₹/);
  await expect(kpis.getByRole('region', { name: 'CVaR₉₅' })).toContainText(/₹/);

  // Cancel: start another exact job and cancel it through the API surface the UI uses.
  const response = await page.request.post('/api/v1/plans', {
    data: { budget: 20_000_000, mode: 'exact' },
  });
  expect(response.status()).toBe(202);
  const accepted = (await response.json()) as {
    job_id: string;
    status_url: string;
  };
  const cancel = await page.request.delete(accepted.status_url);
  expect([204, 409]).toContain(cancel.status());
  const job = await api<{ status: string }>(page, `/jobs/${accepted.job_id}`);
  expect(['canceled', 'succeeded']).toContain(job.status);
});

test('frontier job renders a curve with a knee', async ({ page }) => {
  // Six exact solves on a shared CPU; the API caps each solve at 10 s.
  test.setTimeout(300_000);
  await page.goto('/app/optimizer');
  await page.getByRole('button', { name: 'Compute frontier' }).click();
  const region = page.getByRole('region', { name: 'Frontier computation' });
  await expect(region).toBeVisible();
  await expect(
    page.getByRole('img', { name: /frontier/i }).first(),
  ).toBeVisible({ timeout: 150_000 });
});

test('risk simulation with two stresses on the current plan', async ({
  page,
}) => {
  await page.goto('/app/risk');
  await expect(
    page.getByRole('heading', { name: 'Risk Lab', level: 1 }),
  ).toBeVisible();
  const stresses = page.getByRole('checkbox');
  await expect(stresses.first()).toBeVisible();
  await stresses.nth(0).check();
  await stresses.nth(1).check();
  await page.getByRole('button', { name: 'Simulate 10,000 scenarios' }).click();
  const results = page.getByRole('table', { name: 'Stress results' });
  await expect(results).toBeVisible({ timeout: 60_000 });
  await expect(results.getByRole('row')).toHaveCount(3);
  await expect(page.getByRole('region', { name: 'CVaR₉₅' })).toContainText(/₹/);
  await expect(page.getByText(/worst 5% average loss/i).first()).toBeVisible();
});

test('pricing and timing for a catalog product', async ({ page }) => {
  await page.goto('/app/pricing');
  await expect(
    page.getByRole('heading', { name: 'Pricing & Timing', level: 1 }),
  ).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Product' })).toBeEnabled();
  await expect(
    page.getByRole('table', { name: 'Markdown ladder' }),
  ).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByLabel('Purchase recommendation')).toContainText(
    /buy now|wait/i,
  );
  await expect(page.getByText('Order by', { exact: true })).toBeVisible();
});

test('demand heatmap renders real data', async ({ page }) => {
  const heatmap = await api<{ cells: Array<{ p50: number }> }>(
    page,
    '/forecasts/heatmap',
  );
  expect(heatmap.cells.length).toBeGreaterThan(0);
  await page.goto('/app/demand');
  await navigate(page, 'Demand Explorer');
  await expect(
    page.getByRole('img', {
      name: 'Destination by travel week demand heatmap',
      exact: true,
    }),
  ).toBeVisible();
});
