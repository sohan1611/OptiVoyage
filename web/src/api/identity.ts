import { create } from 'zustand';
import { readPreference, writePreference } from '@/lib/storage';
import type { AccountSession, Me, Role } from './types';

export const demoRoleHeader = 'X-OptiVoyage-Demo-Role';
export const demoRoleKey = 'optivoyage-demo-role';
export const accessTokenKey = 'optivoyage-access-token';
export const accessTokenExpiryKey = 'optivoyage-access-token-expiry';
const signInMethodKey = 'optivoyage-sign-in-method';
export type AccountSignInMethod = Me['sign_in_methods'][number];

export const roles = ['buyer', 'analyst', 'approver', 'admin'] as const;

export const roleLabel: Record<Role, string> = {
  buyer: 'Buyer',
  analyst: 'Analyst',
  approver: 'Approver',
  admin: 'Admin',
};

export function isRole(value: unknown): value is Role {
  return roles.some((role) => role === value);
}

function readCredential(): {
  token: string;
  expiresAt?: string;
  method?: AccountSignInMethod;
} {
  try {
    const method = window.sessionStorage.getItem(signInMethodKey);
    return {
      token: window.sessionStorage.getItem(accessTokenKey) ?? '',
      expiresAt:
        window.sessionStorage.getItem(accessTokenExpiryKey) ?? undefined,
      method: method === 'password' || method === 'google' ? method : undefined,
    };
  } catch {
    return { token: '', expiresAt: undefined, method: undefined };
  }
}

function saveCredential(
  token: string,
  expiresAt?: string,
  method?: AccountSignInMethod,
) {
  try {
    if (token) window.sessionStorage.setItem(accessTokenKey, token);
    else window.sessionStorage.removeItem(accessTokenKey);
    if (token && expiresAt)
      window.sessionStorage.setItem(accessTokenExpiryKey, expiresAt);
    else window.sessionStorage.removeItem(accessTokenExpiryKey);
    if (token && method) window.sessionStorage.setItem(signInMethodKey, method);
    else window.sessionStorage.removeItem(signInMethodKey);
  } catch {
    // Credentials remain available in memory for the current visit.
  }
}

type Identity = {
  demoRole: Role;
  token: string;
  expiresAt?: string;
  mode?: Me['auth_mode'];
  signInMethod?: AccountSignInMethod;
  signIn: 'required' | 'expired' | undefined;
  revision: number;
  /** Changes only at a credential boundary. Demo roles share the same tenant. */
  session: number;
};

const initialIdentity = (): Identity => {
  const preference = readPreference(demoRoleKey);
  const { token, expiresAt, method } = readCredential();
  const expired = Boolean(
    token && expiresAt && !(Date.parse(expiresAt) > Date.now()),
  );
  if (expired) saveCredential('');
  return {
    demoRole: isRole(preference) ? preference : 'buyer',
    token: expired ? '' : token,
    expiresAt: expired || !token ? undefined : expiresAt,
    mode: token ? (expiresAt ? 'accounts' : 'token') : undefined,
    signInMethod: !expired && token && expiresAt ? method : undefined,
    signIn: expired ? 'expired' : undefined,
    revision: 0,
    session: 0,
  };
};

export const useIdentity = create<Identity>(initialIdentity);

export const hasPrivateIdentity = (state: Identity) =>
  Boolean(state.token) || state.mode === 'token';

export const needsTokenSignIn = (state: Identity) =>
  state.mode === 'token' && Boolean(state.signIn);

export function setDemoRole(role: Role) {
  const current = useIdentity.getState();
  if (hasPrivateIdentity(current) || role === current.demoRole) return;
  writePreference(demoRoleKey, role);
  useIdentity.setState({ demoRole: role, revision: current.revision + 1 });
}

function replaceCredential(
  token: string,
  mode: Me['auth_mode'],
  signIn: Identity['signIn'],
  expiresAt?: string,
  method?: AccountSignInMethod,
) {
  const { revision, session } = useIdentity.getState();
  saveCredential(token, expiresAt, method);
  useIdentity.setState({
    token,
    expiresAt,
    mode,
    signIn,
    signInMethod: method,
    revision: revision + 1,
    session: session + 1,
  });
}

export function setAccessToken(token: string) {
  replaceCredential(token, 'token', token ? undefined : 'required');
}

export function setAccountSession(
  session: Pick<AccountSession, 'access_token' | 'expires_at'>,
  method: AccountSignInMethod = 'password',
) {
  if (!(Date.parse(session.expires_at) > Date.now())) {
    replaceCredential('', 'accounts', 'expired');
    return;
  }
  replaceCredential(
    session.access_token,
    'accounts',
    undefined,
    session.expires_at,
    method,
  );
}

export function clearAccountSession() {
  replaceCredential('', 'accounts', undefined);
}

export function acceptAuthMode(mode: Me['auth_mode'], revision: number) {
  const current = useIdentity.getState();
  if (current.revision !== revision || current.mode === mode) return;
  if (mode === 'off' && (current.token || current.signIn))
    replaceCredential('', mode, undefined);
  else useIdentity.setState({ mode });
}

export function requireSignIn(revision: number) {
  const current = useIdentity.getState();
  if (current.revision !== revision || (current.signIn && !current.token))
    return;
  replaceCredential(
    '',
    current.mode === 'accounts' ? 'accounts' : 'token',
    current.token ? 'expired' : 'required',
  );
}

/** Rechecks the expiry before requests so a resumed tab cannot send an expired credential. */
export function expireAccessToken() {
  const { token, expiresAt, revision } = useIdentity.getState();
  if (token && expiresAt && !(Date.parse(expiresAt) > Date.now()))
    requireSignIn(revision);
}

let expiryTimer: ReturnType<typeof setTimeout> | undefined;
function scheduleExpiry({ token, expiresAt }: Identity) {
  clearTimeout(expiryTimer);
  if (!token || !expiresAt) return;
  const delay = Math.min(
    2_147_483_647,
    Math.max(0, Date.parse(expiresAt) - Date.now()),
  );
  expiryTimer = setTimeout(() => {
    expireAccessToken();
    const current = useIdentity.getState();
    if (current.token === token && current.expiresAt === expiresAt)
      scheduleExpiry(current);
  }, delay);
}

useIdentity.subscribe((next, previous) => {
  if (next.token !== previous.token || next.expiresAt !== previous.expiresAt)
    scheduleExpiry(next);
});
scheduleExpiry(useIdentity.getState());

/** The native job stream cannot send custom headers. Poll with the typed client when identity needs one. */
export function useJobPolling() {
  return useIdentity(
    (state) => hasPrivateIdentity(state) || state.demoRole !== 'buyer',
  );
}
