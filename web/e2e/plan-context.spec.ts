import { expect, test, type Page } from '@playwright/test';
import { navigate, waitForPlan } from './helpers';

const savedPlan = 'mock-saved-plan';
const riskPlan = 'mock-risk-plan';
const context = (page: Page) =>
  page.getByRole('group', { name: 'Plan context', exact: true });

async function expectPlan(
  page: Page,
  id: string,
  budget: string,
  name: string,
) {
  await expect
    .poll(() => new URL(page.url()).searchParams.get('plan'))
    .toBe(id);
  await expect(context(page)).toContainText(name + ' · ' + budget);
  await expect(context(page)).toContainText('As of 20 Nov 2026');
  await expect(page.getByRole('banner')).toContainText(budget);
}

for (const theme of ['light', 'dark'] as const) {
  test.describe(theme, () => {
    test.use({ colorScheme: theme, viewport: { width: 1440, height: 950 } });

    test('keeps a budget draft out of other modules until the next plan is created', async ({
      page,
    }) => {
      await page.goto('/app/command-center?plan=' + savedPlan);
      await waitForPlan(page);
      await page.getByText('Rename plan', { exact: true }).click();
      await page
        .getByRole('textbox', { name: 'Plan name' })
        .fill('November shortlist');
      await page.getByRole('button', { name: 'Save name' }).click();
      await expectPlan(page, savedPlan, '₹5.00 Cr', 'November shortlist');

      const budget = page.getByRole('textbox', { name: /Maximum buy budget/ });
      await budget.fill('2.5 Cr');
      await expect(
        page.getByText(
          'Unsaved budget: ₹2.50 Cr. The selected plan uses ₹5.00 Cr.',
        ),
      ).toBeVisible();
      for (const route of [
        'Risk Lab',
        'Pricing & Timing',
        'Procurement orders',
      ]) {
        await navigate(page, route);
        await expectPlan(page, savedPlan, '₹5.00 Cr', 'November shortlist');
        await expect(page.getByText(/Unsaved budget/)).toHaveCount(0);
      }
      await navigate(page, 'Command Center');
      await expect(budget).toHaveValue('₹2,50,00,000');
      await page
        .getByRole('button', { name: 'Run optimization', exact: true })
        .click();
      await expect
        .poll(() => new URL(page.url()).searchParams.get('plan'))
        .not.toBe(savedPlan);
      const newPlan = new URL(page.url()).searchParams.get('plan')!;
      await expectPlan(page, newPlan, '₹2.50 Cr', 'Plan');
      await expect(page.getByText(/Unsaved budget/)).toHaveCount(0);
      for (const route of [
        'Risk Lab',
        'Pricing & Timing',
        'Procurement orders',
      ]) {
        await navigate(page, route);
        await expectPlan(page, newPlan, '₹2.50 Cr', 'Plan');
      }
      for (let step = 0; step < 4; step++) await page.goBack();
      await expectPlan(page, savedPlan, '₹5.00 Cr', 'November shortlist');
      await expect(budget).toHaveValue('₹5,00,00,000');
    });

    test('distinguishes equal budgets and confirms switching away from a draft', async ({
      page,
    }) => {
      await page.goto('/app/command-center?plan=' + riskPlan);
      await expectPlan(page, riskPlan, '₹5.00 Cr', 'Plan');
      await page.goto('/app/command-center?plan=' + savedPlan);
      await waitForPlan(page);
      const picker = page.getByRole('combobox', { name: 'Selected plan' });
      await expect(
        picker.getByRole('option', { name: /₹5\.00 Cr · Balanced · Fast/ }),
      ).toHaveCount(1);
      await expect(
        picker.getByRole('option', { name: /₹5\.00 Cr · Risk-averse · Fast/ }),
      ).toHaveCount(1);
      const budget = page.getByRole('textbox', { name: /Maximum buy budget/ });
      await budget.fill('2.5 Cr');
      await picker.selectOption(riskPlan);
      const dialog = page.getByRole('dialog', {
        name: 'Discard the unsaved budget?',
      });
      await expect(dialog).toBeVisible();
      await dialog.getByRole('button', { name: 'Keep editing' }).click();
      await expect(dialog).toBeHidden();
      await expect(picker).toHaveValue(savedPlan);
      await expect(page.getByText(/Unsaved budget/)).toBeVisible();
      await picker.selectOption(riskPlan);
      await dialog
        .getByRole('button', { name: 'Discard and switch plan' })
        .click();
      await expectPlan(page, riskPlan, '₹5.00 Cr', 'Plan');
      await expect(budget).toHaveValue('₹5,00,00,000');
      await expect(page.getByText(/Unsaved budget/)).toHaveCount(0);
    });
  });
}
