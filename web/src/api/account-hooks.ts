import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import { useIdentity } from './identity';
import type { Role, UserAccount } from './types';

export function useAccountUsers(enabled: boolean) {
  const revision = useIdentity((state) => state.revision);
  return useQuery({
    queryKey: ['account-users', revision],
    queryFn: ({ signal }) => api.listUsers(signal),
    enabled,
  });
}

export function useUpdateUserRole(id: string, self: boolean) {
  const cache = useQueryClient();
  const revision = useIdentity((state) => state.revision);
  const key = ['account-users', revision];
  return useMutation({
    mutationFn: (role: Role) => api.updateUserRole(id, role),
    onSuccess: async (updated) => {
      cache.setQueryData<UserAccount[]>(key, (users) =>
        users?.map((user) => (user.id === updated.id ? updated : user)),
      );
      if (self) await cache.invalidateQueries({ queryKey: ['me', revision] });
    },
  });
}
