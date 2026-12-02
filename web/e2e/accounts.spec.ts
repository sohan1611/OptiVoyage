import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
const mockAccountEmail = 'admin@example.test';
const mockAccountPassword = 'mock-workspace-passphrase';
const mockWorkspace = 'traveldesk';

for (const theme of ['light', 'dark'] as const) {
  test(`signs into a built-in account from the account menu in ${theme}`, async ({
    page,
  }) => {
    const width = theme === 'dark' ? 360 : 1440;
    await page.setViewportSize({ width, height: 780 });
    await page.addInitScript(
      ({ key, theme }) => {
        sessionStorage.setItem(key, 'google');
        localStorage.setItem('optivoyage-theme', theme);
        Reflect.set(window, 'google', {
          accounts: {
            id: {
              initialize() {},
              renderButton(host: HTMLElement, options: { theme: string }) {
                const button = document.createElement('button');
                button.type = 'button';
                button.textContent = 'Sign in with Google';
                button.dataset.theme = options.theme;
                host.append(button);
              },
            },
          },
        });
      },
      { key: 'optivoyage-mock-accounts', theme },
    );
    await page.goto('/app/settings');
    const trigger = page.getByRole('button', {
      name: 'Account and appearance',
    });
    await trigger.click();
    await page.getByRole('menuitem', { name: 'Sign in', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Sign in', exact: true });
    await expect(dialog.getByLabel('Email')).toBeFocused();
    const google = dialog.getByRole('button', { name: 'Sign in with Google' });
    await expect(google).toBeVisible();
    await expect(google).toHaveAttribute(
      'data-theme',
      theme === 'dark' ? 'filled_black' : 'outline',
    );
    const result = await new AxeBuilder({ page }).analyze();
    expect(
      result.violations.filter(({ impact }) =>
        ['serious', 'critical'].includes(impact ?? ''),
      ),
    ).toEqual([]);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await dialog.getByLabel('Email').fill(mockAccountEmail);
    await dialog.getByLabel('Password').fill(mockAccountPassword);
    await dialog.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(dialog).toBeHidden();
    await expect(trigger).toBeFocused();
    await trigger.click();
    const menu = page.getByRole('menu');
    await expect(menu.getByText(mockAccountEmail + ' · Admin')).toBeVisible();
    await expect(menu.getByText('Workspace ' + mockWorkspace)).toBeVisible();
    await expect(menu.getByText('Demo role')).toHaveCount(0);

    await page.keyboard.press('Escape');
    if (width < 1024)
      await page.getByRole('button', { name: 'Open navigation' }).click();
    await page.getByRole('link', { name: 'Users & access' }).click();
    await expect(
      page.getByRole('heading', { name: 'Users & access' }),
    ).toBeVisible();
    await expect(
      page.getByRole('table', { name: 'Workspace users' }),
    ).toBeVisible();
    const usersAxe = await new AxeBuilder({ page }).analyze();
    expect(
      usersAxe.violations.filter(({ impact }) =>
        ['serious', 'critical'].includes(impact ?? ''),
      ),
    ).toEqual([]);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
  });
}
