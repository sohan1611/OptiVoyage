import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import type { ProductsParams } from './types';

export const queryKeys = {
  meta: ['meta'] as const,
  destinations: ['destinations'] as const,
  products: (params: ProductsParams = {}) => ['products', params] as const,
  plan: (planId: string) => ['plan', planId] as const,
};
export function useMeta() {
  return useQuery({
    queryKey: queryKeys.meta,
    queryFn: ({ signal }) => api.meta(signal),
  });
}
export function useDestinations() {
  return useQuery({
    queryKey: queryKeys.destinations,
    queryFn: ({ signal }) => api.destinations(signal),
  });
}
export function useProducts(params: ProductsParams = {}) {
  return useQuery({
    queryKey: queryKeys.products(params),
    queryFn: ({ signal }) => api.products(params, signal),
  });
}
export function useCreatePlan() {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: api.createPlan,
    onSuccess: (plan) => cache.setQueryData(queryKeys.plan(plan.plan_id), plan),
  });
}
export function usePlan(planId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.plan(planId ?? ''),
    enabled: Boolean(planId),
    queryFn: ({ signal }) => api.plan(planId!, signal),
  });
}
