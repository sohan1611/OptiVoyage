import { create } from 'zustand';
import { readPreference, writePreference } from '@/lib/storage';
import type { Me, Role } from './types';

export const demoRoleHeader = 'X-OptiVoyage-Demo-Role';
export const demoRoleKey = 'optivoyage-demo-role';
export const accessTokenKey = 'optivoyage-access-token';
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

function storedToken() {
  try {
    return window.sessionStorage.getItem(accessTokenKey) ?? '';
  } catch {
    return '';
  }
}

function saveToken(token: string) {
  try {
    if (token) window.sessionStorage.setItem(accessTokenKey, token);
    else window.sessionStorage.removeItem(accessTokenKey);
  } catch {
    // Credentials remain available in memory for the current visit.
  }
}

type Identity = {
  demoRole: Role;
  token: string;
  mode?: Me['auth_mode'];
  signIn: 'required' | 'expired' | undefined;
  revision: number;
  /** Changes only at a credential boundary. Demo roles share the same tenant. */
  session: number;
};

const initialIdentity = (): Identity => {
  const preference = readPreference(demoRoleKey);
  const token = storedToken();
  return {
    demoRole: isRole(preference) ? preference : 'buyer',
    token,
    mode: token ? 'token' : undefined,
    signIn: undefined,
    revision: 0,
    session: 0,
  };
};

export const useIdentity = create<Identity>(initialIdentity);

export function setDemoRole(role: Role) {
  const current = useIdentity.getState();
  if (current.mode === 'token' || role === current.demoRole) return;
  writePreference(demoRoleKey, role);
  useIdentity.setState({ demoRole: role, revision: current.revision + 1 });
}

export function setAccessToken(token: string) {
  const current = useIdentity.getState();
  saveToken(token);
  useIdentity.setState({
    token,
    mode: 'token',
    signIn: token ? undefined : 'required',
    revision: current.revision + 1,
    session: current.session + 1,
  });
}

export function acceptAuthMode(mode: Me['auth_mode'], revision: number) {
  const current = useIdentity.getState();
  if (current.revision !== revision || current.mode === mode) return;
  if (mode === 'off' && current.token) {
    saveToken('');
    useIdentity.setState({
      token: '',
      mode,
      signIn: undefined,
      revision: revision + 1,
      session: current.session + 1,
    });
  } else useIdentity.setState({ mode });
}

export function requireSignIn(revision: number) {
  const current = useIdentity.getState();
  if (current.revision !== revision || current.signIn) return;
  saveToken('');
  useIdentity.setState({
    token: '',
    mode: 'token',
    signIn: current.token ? 'expired' : 'required',
    revision: revision + 1,
    session: current.session + 1,
  });
}

/** The native job stream cannot send custom headers. Poll with the typed client when identity needs one. */
export function useJobPolling() {
  return useIdentity(
    (state) => state.mode === 'token' || state.demoRole !== 'buyer',
  );
}
