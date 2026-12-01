/// <reference types="node" />
import { webcrypto } from 'node:crypto';
import { QueryClient } from '@tanstack/react-query';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import { setAccountSession } from '@/api/identity';
import { Sidebar } from '@/components/layout/sidebar';
import {
  accountsMockKey,
  mockAccountEmail,
  mockAccountPassword,
  mockMemberEmail,
  mockWorkspace,
} from '@/mocks/account-fixtures';
import { renderWorkspace } from '@/test/render-workspace';
import Users from './users';

function openUsers() {
  return renderWorkspace(
    '/app/users',
    () => (
      <>
        <Sidebar />
        <Users />
      </>
    ),
    new QueryClient(),
  );
}

beforeEach(() => {
  sessionStorage.setItem(accountsMockKey, 'on');
  vi.stubGlobal('crypto', webcrypto);
});
afterEach(() => vi.unstubAllGlobals());

describe('Users & access', () => {
  it('shows tenant users to an account admin and saves an updated role', async () => {
    setAccountSession(
      await api.loginAccount({
        email: mockAccountEmail,
        password: mockAccountPassword,
      }),
    );
    const patch = vi.spyOn(api, 'updateUserRole');
    openUsers();
    const table = within(
      await screen.findByRole('table', { name: 'Workspace users' }),
    );
    expect(
      await screen.findByRole('link', { name: 'Users & access' }),
    ).toBeVisible();
    expect(
      screen.getByRole('heading', { name: 'Workspace ' + mockWorkspace }),
    ).toBeVisible();
    expect(table.getAllByRole('row')).toHaveLength(3);
    const member = within(
      table.getByRole('row', { name: new RegExp(mockMemberEmail) }),
    );
    expect(member.getByRole('cell', { name: 'Buyer' })).toBeVisible();
    await userEvent.selectOptions(
      member.getByRole('combobox', { name: 'Role for ' + mockMemberEmail }),
      'approver',
    );
    await userEvent.click(
      member.getByRole('button', { name: 'Save role for ' + mockMemberEmail }),
    );
    expect(await member.findByRole('cell', { name: 'Approver' })).toBeVisible();
    expect(await member.findByRole('status')).toHaveTextContent('Role saved.');
    expect(patch).toHaveBeenCalledWith(expect.any(String), 'approver');
  });

  it('hides the entry and skips the admin query for a signed-in buyer', async () => {
    setAccountSession(
      await api.loginAccount({
        email: mockMemberEmail,
        password: mockAccountPassword,
      }),
    );
    const list = vi.spyOn(api, 'listUsers');
    openUsers();
    await screen.findByRole('heading', {
      name: 'Administrator access required',
    });
    expect(
      screen.queryByRole('link', { name: 'Users & access' }),
    ).not.toBeInTheDocument();
    expect(list).not.toHaveBeenCalled();
  });
});
