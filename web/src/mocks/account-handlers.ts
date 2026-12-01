import { http, HttpResponse } from 'msw';
import { z } from 'zod';
import { roles } from '@/api/identity';
import { mockProblem } from './identity';
import {
  currentMockAccount,
  findMockAccount,
  issueMockSession,
  listMockAccounts,
  mockAccountPassword,
  mockAccountsCapability,
  mockPasswordDigest,
  registerMockAccount,
  revokeMockSessions,
} from './account-fixtures';

const credentials = z.object({
  email: z.email().max(254),
  password: z.string().min(1).max(1024),
});
const passwords = z.object({
  current_password: z.string().min(1).max(1024),
  new_password: z.string().min(1).max(1024),
});
const roleChange = z.object({ role: z.enum(roles) });
const inactive = () =>
  mockProblem(404, 'Not found', 'Account sign-in is disabled.');
const unauthorized = () =>
  mockProblem(401, 'Unauthorized', 'Sign in with a valid access token.');
const denied = () =>
  mockProblem(403, 'Forbidden', 'An account administrator is required.');
const weakPassword = () =>
  mockProblem(
    422,
    'Invalid password',
    'Choose a password of at least 10 characters.',
  );
const sessionHeaders = { 'Cache-Control': 'no-store' };

export function createAccountHandlers(pause: () => Promise<void>) {
  return [
    http.post('*/api/v1/auth/register', async ({ request }) => {
      await pause();
      const capability = mockAccountsCapability();
      if (!capability.available) return inactive();
      if (!capability.signup_available)
        return mockProblem(
          403,
          'Sign-up disabled',
          'Public sign-up is disabled.',
        );
      const parsed = credentials.safeParse(await request.json());
      if (!parsed.success)
        return mockProblem(
          422,
          'Invalid account details',
          'Enter a valid email and password.',
        );
      const email = parsed.data.email.toLowerCase();
      if (parsed.data.password.length < 10) return weakPassword();
      if (findMockAccount(email))
        return mockProblem(
          409,
          'Account unavailable',
          'This email cannot be registered.',
        );
      const account = registerMockAccount(
        email,
        await mockPasswordDigest(parsed.data.password),
      );
      return HttpResponse.json(issueMockSession(account), {
        status: 201,
        headers: sessionHeaders,
      });
    }),
    http.post('*/api/v1/auth/login', async ({ request }) => {
      await pause();
      if (!mockAccountsCapability().available) return inactive();
      const parsed = credentials.safeParse(await request.json());
      if (!parsed.success)
        return mockProblem(
          422,
          'Invalid account details',
          'Enter a valid email and password.',
        );
      const account = findMockAccount(parsed.data.email);
      if (!account || account.lockedUntil > Date.now())
        return mockProblem(
          401,
          'Unauthorized',
          'Email or password is incorrect',
        );
      const expected =
        account.digest ?? (await mockPasswordDigest(mockAccountPassword));
      if ((await mockPasswordDigest(parsed.data.password)) !== expected) {
        account.failures += 1;
        if (account.failures >= 5)
          account.lockedUntil = Date.now() + 15 * 60_000;
        return mockProblem(
          401,
          'Unauthorized',
          'Email or password is incorrect',
        );
      }
      account.failures = 0;
      account.lockedUntil = 0;
      return HttpResponse.json(issueMockSession(account), {
        headers: sessionHeaders,
      });
    }),
    http.post('*/api/v1/auth/logout', async ({ request }) => {
      await pause();
      if (!mockAccountsCapability().available) return inactive();
      const account = currentMockAccount(request);
      if (!account) return unauthorized();
      revokeMockSessions(account.user.email);
      return new HttpResponse(null, { status: 204 });
    }),
    http.post('*/api/v1/auth/password', async ({ request }) => {
      await pause();
      if (!mockAccountsCapability().available) return inactive();
      const account = currentMockAccount(request);
      if (!account) return unauthorized();
      const parsed = passwords.safeParse(await request.json());
      if (!parsed.success)
        return mockProblem(
          422,
          'Invalid password',
          'Enter your current and new passwords.',
        );
      const expected =
        account.digest ?? (await mockPasswordDigest(mockAccountPassword));
      if ((await mockPasswordDigest(parsed.data.current_password)) !== expected)
        return mockProblem(
          401,
          'Unauthorized',
          'Current password is incorrect.',
        );
      if (parsed.data.new_password.length < 10) return weakPassword();
      account.digest = await mockPasswordDigest(parsed.data.new_password);
      revokeMockSessions(account.user.email);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get('*/api/v1/admin/users', async ({ request }) => {
      await pause();
      if (!mockAccountsCapability().available) return inactive();
      const actor = currentMockAccount(request);
      if (!actor || actor.user.role !== 'admin') return denied();
      return HttpResponse.json(
        listMockAccounts(actor.user.tenant).map(({ user }) => user),
      );
    }),
    http.patch('*/api/v1/admin/users/:id', async ({ params, request }) => {
      await pause();
      if (!mockAccountsCapability().available) return inactive();
      const actor = currentMockAccount(request);
      if (!actor || actor.user.role !== 'admin') return denied();
      const account = listMockAccounts(actor.user.tenant).find(
        ({ user }) => user.id === params.id,
      );
      if (!account)
        return mockProblem(
          404,
          'Account not found',
          'No such account in this workspace.',
        );
      const parsed = roleChange.safeParse(await request.json());
      if (!parsed.success)
        return mockProblem(422, 'Invalid role', 'Choose a role for the user.');
      if (account.user.role !== parsed.data.role) {
        account.user.role = parsed.data.role;
        revokeMockSessions(account.user.email);
      }
      return HttpResponse.json(account.user);
    }),
  ];
}
