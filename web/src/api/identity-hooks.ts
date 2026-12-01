import { useQuery } from '@tanstack/react-query';
import { api } from './client';
import { acceptAuthMode, needsTokenSignIn, useIdentity } from './identity';
import { useAccountsCapability } from './capabilities';

export const permissionActions = {
  'plan:write': 'create plans or run analyses',
  'ops:write': 'operate live inventory sessions',
  'order:draft': 'draft or submit procurement orders',
  'order:approve': 'approve or reject procurement orders',
  'audit:read': 'read the audit trail',
  'data:publish': 'publish imported datasets',
} as const;

type Permission = keyof typeof permissionActions;

export function useMe() {
  const revision = useIdentity((state) => state.revision);
  const signIn = useIdentity(needsTokenSignIn);
  return useQuery({
    queryKey: ['me', revision],
    queryFn: async ({ signal }) => {
      const me = await api.me(signal);
      acceptAuthMode(me.auth_mode, revision);
      return me;
    },
    enabled: !signIn,
    retry: false,
  });
}

export function useCanManageUsers() {
  const { data: me, error } = useMe();
  const accounts = useAccountsCapability();
  return (
    !error &&
    accounts?.available === true &&
    me?.auth_mode === 'accounts' &&
    me.signed_in &&
    me.role === 'admin'
  );
}

export function usePermission(permission: Permission) {
  const identity = useMe();
  const signIn = useIdentity(needsTokenSignIn);
  const allowed =
    identity.data?.permissions.includes(permission) === true &&
    !identity.error &&
    !signIn;
  const reason = allowed
    ? undefined
    : signIn
      ? 'Sign in to ' + permissionActions[permission] + '.'
      : identity.error
        ? 'Unable to check your permissions. Retry from the account menu.'
        : identity.data
          ? 'Your role does not have permission to ' +
            permissionActions[permission] +
            '.'
          : undefined;
  return {
    allowed,
    reason,
    pending: !identity.data && !identity.error && !signIn,
  };
}
