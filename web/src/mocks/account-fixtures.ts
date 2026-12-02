import type {
  AccountSession,
  AccountsCapability,
  UserAccount,
} from '@/api/types';

export const accountsMockKey = 'optivoyage-mock-accounts';
export const mockAccountEmail = 'admin@example.test';
export const mockMemberEmail = 'member@example.test';
export const mockAccountPassword = 'mock-workspace-passphrase';
export const mockWorkspace = 'traveldesk';

export function mockAccountsCapability(): AccountsCapability {
  let setting: string | null = null;
  try {
    setting = window.sessionStorage.getItem(accountsMockKey);
  } catch {
    // Keep normal demo behavior without browser storage.
  }
  const google = setting === 'google';
  const available = google || setting === 'on' || setting === 'invite-only';
  return {
    available,
    signup_available: setting === 'on' || google,
    google_available: google,
    google_client_id: google
      ? 'mock-google-client.apps.googleusercontent.com'
      : null,
    reason: available ? null : 'Account sign-in is disabled.',
    alternative: null,
  };
}

type MockAccount = {
  user: UserAccount;
  digest?: string;
  failures: number;
  lockedUntil: number;
};
const accounts = new Map<string, MockAccount>();
const sessions = new Map<string, { email: string; expiresAt: number }>();

export function resetMockAccounts() {
  accounts.clear();
  sessions.clear();
  for (const [email, suffix, role] of [
    [mockAccountEmail, '1', 'admin'],
    [mockMemberEmail, '2', 'buyer'],
  ] as const) {
    accounts.set(email, {
      user: {
        id: '70000000-0000-4000-8000-00000000000' + suffix,
        email,
        tenant: mockWorkspace,
        role,
        created_at: '2026-11-20T06:00:00Z',
        last_login_at: null,
      },
      failures: 0,
      lockedUntil: 0,
    });
  }
}
resetMockAccounts();

export function findMockAccount(email: string) {
  return accounts.get(email.trim().toLowerCase());
}

export function registerMockAccount(email: string, digest: string) {
  const id = crypto.randomUUID();
  const entry: MockAccount = {
    user: {
      id,
      email,
      tenant: 'user-' + id.replaceAll('-', '').slice(0, 12),
      role: 'admin',
      created_at: new Date().toISOString(),
      last_login_at: null,
    },
    digest,
    failures: 0,
    lockedUntil: 0,
  };
  accounts.set(email, entry);
  return entry;
}

export async function mockPasswordDigest(password: string) {
  const bytes = new Uint8Array(
    await crypto.subtle.digest('SHA-256', new TextEncoder().encode(password)),
  );
  return [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

export function issueMockSession(account: MockAccount): AccountSession {
  const expiresAt = Date.now() + 15 * 60_000;
  const access_token = 'mock-account-' + crypto.randomUUID();
  sessions.set(access_token, { email: account.user.email, expiresAt });
  account.user.last_login_at = new Date().toISOString();
  return {
    user: account.user,
    access_token,
    expires_at: new Date(expiresAt).toISOString(),
  };
}

export function currentMockAccount(request: Request) {
  const token = request.headers
    .get('authorization')
    ?.match(/^Bearer (.+)$/i)?.[1];
  if (!token) return;
  const session = sessions.get(token);
  if (!session || session.expiresAt <= Date.now()) return;
  return accounts.get(session.email);
}

export function revokeMockSessions(email: string) {
  for (const [token, session] of sessions) {
    if (session.email === email) sessions.delete(token);
  }
}

export function listMockAccounts(tenant: string) {
  return [...accounts.values()]
    .filter(({ user }) => user.tenant === tenant)
    .sort((a, b) => a.user.email.localeCompare(b.user.email));
}
