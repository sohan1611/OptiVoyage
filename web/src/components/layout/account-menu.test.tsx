/// <reference types="node" />
import { webcrypto } from 'node:crypto';
import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http } from 'msw';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import {
  accessTokenExpiryKey,
  accessTokenKey,
  demoRoleHeader,
  setAccountSession,
  useIdentity,
} from '@/api/identity';
import { Providers } from '@/app/providers';
import {
  accountsMockKey,
  mockAccountEmail,
  mockAccountPassword,
  mockWorkspace,
} from '@/mocks/account-fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { renderWorkspace } from '@/test/render-workspace';
import { AccountMenu } from './account-menu';

const trigger = () =>
  screen.getByRole('button', { name: 'Account and appearance' });

function openAccountArea() {
  return renderWorkspace(
    '/app/settings',
    () => (
      <Providers>
        <AccountMenu />
      </Providers>
    ),
    new QueryClient(),
  );
}

async function openMenu() {
  await userEvent.click(
    await screen.findByRole('button', { name: 'Account and appearance' }),
  );
  return within(await screen.findByRole('menu'));
}

async function dialogFor(
  action: 'Sign in' | 'Create account' | 'Change password',
) {
  const menu = await openMenu();
  await userEvent.click(await menu.findByRole('menuitem', { name: action }));
  return within(await screen.findByRole('dialog', { name: action }));
}

async function submitCredentials(
  dialog: Awaited<ReturnType<typeof dialogFor>>,
  email: string,
  password: string,
  action: string,
) {
  await userEvent.type(dialog.getByLabelText('Email'), email);
  await userEvent.type(dialog.getByLabelText('Password'), password);
  await userEvent.click(dialog.getByRole('button', { name: action }));
}

async function signIntoFixture() {
  setAccountSession(
    await api.loginAccount({
      email: mockAccountEmail,
      password: mockAccountPassword,
    }),
  );
}

beforeEach(() => {
  sessionStorage.setItem(accountsMockKey, 'on');
  vi.stubGlobal('crypto', webcrypto);
});

afterEach(() => vi.unstubAllGlobals());

describe('Workspace accounts', () => {
  it('registers, signs in, and sends a bearer credential for the new workspace', async () => {
    const email = 'new-buyer@example.test';
    const password = 'fixture-registration-passphrase';
    const seen: { bearer: boolean; demo: boolean }[] = [];
    server.use(
      http.get('*/api/v1/me', ({ request }) => {
        seen.push({
          bearer:
            request.headers
              .get('authorization')
              ?.startsWith('Bearer mock-account-') === true,
          demo: request.headers.has(demoRoleHeader),
        });
        return undefined;
      }),
    );
    openAccountArea();
    const form = await dialogFor('Create account');
    expect(form.getByLabelText('Password')).toHaveAttribute('type', 'password');
    await submitCredentials(form, email, password, 'Create account');
    await waitFor(() =>
      expect(sessionStorage.getItem(accessTokenKey)).toMatch(/^mock-account-/),
    );
    expect(sessionStorage.getItem(accessTokenExpiryKey)).toBe(
      useIdentity.getState().expiresAt,
    );
    expect(localStorage.getItem(accessTokenKey)).toBeNull();
    expect(Object.values(sessionStorage)).not.toContain(password);
    expect(Object.values(localStorage)).not.toContain(password);
    await waitFor(() => expect(trigger()).toHaveFocus());
    const menu = await openMenu();
    expect(await menu.findByText(email + ' · Admin')).toBeVisible();
    expect(menu.getByText(/^Workspace user-/)).toBeVisible();
    expect(menu.queryByText('Demo role')).not.toBeInTheDocument();
    expect(seen).toContainEqual({ bearer: true, demo: false });
  });

  it('announces invalid credentials and returns focus on close', async () => {
    openAccountArea();
    const form = await dialogFor('Sign in');
    expect(form.getByLabelText('Email')).toHaveFocus();
    await submitCredentials(
      form,
      mockAccountEmail,
      'fixture-wrong-password',
      'Sign in',
    );
    expect(await form.findByRole('alert')).toHaveTextContent(
      'Email or password is incorrect',
    );
    expect(sessionStorage.getItem(accessTokenKey)).toBeNull();
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(trigger()).toHaveFocus());
  });

  it('announces a lockout detail supplied by the API', async () => {
    server.use(
      http.post('*/api/v1/auth/login', () =>
        problem(
          429,
          'Temporarily locked',
          'Too many sign-in attempts. Try again in 15 minutes.',
        ),
      ),
    );
    openAccountArea();
    const form = await dialogFor('Sign in');
    await submitCredentials(
      form,
      mockAccountEmail,
      'fixture-wrong-password',
      'Sign in',
    );
    expect(await form.findByRole('alert')).toHaveTextContent(
      'Too many sign-in attempts. Try again in 15 minutes.',
    );
    expect(sessionStorage.getItem(accessTokenKey)).toBeNull();
  });

  it('announces the password policy when registration is rejected', async () => {
    openAccountArea();
    const form = await dialogFor('Create account');
    await submitCredentials(
      form,
      'new-buyer@example.test',
      'short',
      'Create account',
    );
    expect(await form.findByRole('alert')).toHaveTextContent(
      'Choose a password of at least 10 characters.',
    );
  });

  it('changes the password and signs out after the server revokes the session', async () => {
    await signIntoFixture();
    openAccountArea();
    const form = await dialogFor('Change password');
    const newPassword = 'replacement-mock-passphrase';
    await userEvent.type(
      form.getByLabelText('Current password'),
      'fixture-wrong-password',
    );
    await userEvent.type(form.getByLabelText('New password'), newPassword);
    await userEvent.click(
      form.getByRole('button', { name: 'Change password' }),
    );
    expect(await form.findByRole('alert')).toHaveTextContent(
      'Current password is incorrect.',
    );
    expect(sessionStorage.getItem(accessTokenKey)).toBeTruthy();
    await userEvent.type(
      form.getByLabelText('Current password'),
      mockAccountPassword,
    );
    await userEvent.type(form.getByLabelText('New password'), newPassword);
    await userEvent.click(
      form.getByRole('button', { name: 'Change password' }),
    );
    await waitFor(() =>
      expect(sessionStorage.getItem(accessTokenKey)).toBeNull(),
    );
    expect(sessionStorage.getItem(accessTokenExpiryKey)).toBeNull();
    const issued = await api.loginAccount({
      email: mockAccountEmail,
      password: newPassword,
    });
    expect(issued.user.email).toBe(mockAccountEmail);
  });

  it('loads the signed-in workspace and discards its cache after logout', async () => {
    await signIntoFixture();
    const logout = vi.spyOn(api, 'logoutAccount');
    openAccountArea();
    const menu = await openMenu();
    expect(await menu.findByText('Workspace ' + mockWorkspace)).toBeVisible();
    await userEvent.click(menu.getByRole('menuitem', { name: 'Sign out' }));
    await waitFor(() =>
      expect(sessionStorage.getItem(accessTokenKey)).toBeNull(),
    );
    expect(logout).toHaveBeenCalledTimes(1);
    const demo = await openMenu();
    expect(await demo.findByText('Tenant demo')).toBeVisible();
    expect(
      demo.queryByText(mockAccountEmail, { exact: false }),
    ).not.toBeInTheDocument();
  });

  it('clears credentials on an unauthorized workspace request', async () => {
    await signIntoFixture();
    openAccountArea();
    const menu = await openMenu();
    await menu.findByText('Workspace ' + mockWorkspace);
    await userEvent.keyboard('{Escape}');
    server.use(
      http.get('*/api/v1/catalog/destinations', () =>
        problem(401, 'Unauthorized', 'Sign in with a valid access token.'),
      ),
    );
    await expect(api.destinations()).rejects.toMatchObject({ status: 401 });
    expect(
      await screen.findByRole('button', { name: 'Sign in again' }),
    ).toBeVisible();
    expect(sessionStorage.getItem(accessTokenKey)).toBeNull();
  });

  it('expires persisted credentials without waiting for an API request', () => {
    vi.useFakeTimers();
    try {
      setAccountSession({
        access_token: 'mock-expiring-session',
        expires_at: new Date(Date.now() + 1000).toISOString(),
      });
      expect(sessionStorage.getItem(accessTokenKey)).toBeTruthy();
      vi.advanceTimersByTime(1000);
      expect(useIdentity.getState()).toMatchObject({
        mode: 'accounts',
        token: '',
        signIn: 'expired',
      });
      expect(sessionStorage.getItem(accessTokenKey)).toBeNull();
      expect(sessionStorage.getItem(accessTokenExpiryKey)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it.each([
    ['off', 'Account sign-in is disabled.', false],
    ['invite-only', 'Public sign-up is disabled.', true],
  ] as const)(
    'shows %s availability and hides public sign-up',
    async (mode, message, showSignIn) => {
      sessionStorage.setItem(accountsMockKey, mode);
      openAccountArea();
      const menu = await openMenu();
      expect(await menu.findByText(message)).toBeVisible();
      if (showSignIn)
        expect(menu.getByRole('menuitem', { name: 'Sign in' })).toBeVisible();
      else
        expect(
          menu.queryByRole('menuitem', { name: 'Sign in' }),
        ).not.toBeInTheDocument();
      expect(
        menu.queryByRole('menuitem', { name: 'Create account' }),
      ).not.toBeInTheDocument();
    },
  );
});
