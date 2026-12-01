import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError } from './client';
import { useIdentity } from './identity';
import { newIdempotencyKey } from './idempotency';
import { recheckMissingPlan } from './planning-store';
import type { OrderAction, OrdersParams } from './types';

const listPrefix = ['orders'] as const;
const detailKey = (id: string, revision: number) =>
  ['order', id, revision] as const;
const auditPrefix = (id: string) => ['order-audit', id] as const;

export function useOrders(params: OrdersParams) {
  const revision = useIdentity((state) => state.revision);
  const signedOut = useIdentity((state) => Boolean(state.signIn));
  return useQuery({
    queryKey: [...listPrefix, revision, params],
    queryFn: ({ signal }) => api.orders(params, signal),
    enabled: !signedOut,
  });
}

export function useOrder(id: string | undefined) {
  const revision = useIdentity((state) => state.revision);
  const signedOut = useIdentity((state) => Boolean(state.signIn));
  return useQuery({
    queryKey: detailKey(id ?? '', revision),
    queryFn: ({ signal }) => api.order(id!, signal),
    enabled: Boolean(id) && !signedOut,
  });
}

export function useDraftOrders() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (planId: string) =>
      api.draftOrders(planId, newIdempotencyKey()),
    onSuccess: () => client.invalidateQueries({ queryKey: listPrefix }),
    onError: (error, planId) => recheckMissingPlan(client, planId, error),
  });
}

export function useOrderTransition(id: string) {
  const revision = useIdentity((state) => state.revision);
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      action,
      version,
      note,
    }: {
      action: OrderAction;
      version: number;
      note?: string;
    }) =>
      api.transitionOrder(id, action, {
        expected_version: version,
        note: note || null,
      }),
    onSuccess: async (order) => {
      client.setQueryData(detailKey(order.order_id, revision), order);
      await Promise.all([
        client.invalidateQueries({ queryKey: listPrefix }),
        client.invalidateQueries({ queryKey: auditPrefix(id) }),
      ]);
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409)
        await Promise.all([
          client.invalidateQueries({ queryKey: ['order', id] }),
          client.invalidateQueries({ queryKey: listPrefix }),
        ]);
    },
  });
}

export function useOrderAudit(id: string, allowed: boolean) {
  const revision = useIdentity((state) => state.revision);
  return useQuery({
    queryKey: [...auditPrefix(id), revision],
    queryFn: ({ signal }) => api.orderAudit(id, signal),
    enabled: allowed,
  });
}
