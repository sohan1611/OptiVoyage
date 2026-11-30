import { useQuery } from '@tanstack/react-query';
import { api } from './client';
import type { SupplierParams } from './types';

export function useSuppliers(params: SupplierParams) {
  return useQuery({
    queryKey: ['suppliers', params],
    queryFn: ({ signal }) => api.suppliers(params, signal),
    retry: false,
  });
}

export function useSupplier(
  id: string | undefined,
  planId: string | undefined,
) {
  return useQuery({
    queryKey: ['supplier', id, planId],
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.supplier(id!, planId, signal),
    retry: false,
  });
}
