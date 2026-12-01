import {
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';
import { api, ApiError } from './client';
import { recheckMissingPlan } from './planning-store';
import type { SupplierParams } from './types';

async function withPlanRecheck<T>(
  client: QueryClient,
  planId: string | null | undefined,
  request: () => Promise<T>,
) {
  try {
    return await request();
  } catch (error) {
    if (
      planId &&
      error instanceof ApiError &&
      (error.title === 'Plan not found' ||
        error.detail?.startsWith('Unknown plan:'))
    )
      await recheckMissingPlan(client, planId, error);
    throw error;
  }
}

export function useSuppliers(params: SupplierParams) {
  const client = useQueryClient();
  return useQuery({
    queryKey: ['suppliers', params],
    queryFn: ({ signal }) =>
      withPlanRecheck(client, params.plan_id, () =>
        api.suppliers(params, signal),
      ),
    retry: false,
  });
}

export function useSupplier(
  id: string | undefined,
  planId: string | undefined,
) {
  const client = useQueryClient();
  return useQuery({
    queryKey: ['supplier', id, planId],
    enabled: Boolean(id),
    queryFn: ({ signal }) =>
      withPlanRecheck(client, planId, () => api.supplier(id!, planId, signal)),
    retry: false,
  });
}
