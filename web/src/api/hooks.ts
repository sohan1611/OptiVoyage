import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import type { OpportunitiesParams, PlanInput, ProductsParams } from './types';

export const queryKeys = {
  demandHeatmap: ['demand-heatmap'] as const,
  itemForecast: (productId: string, driverWeek?: string) =>
    ['item-forecast', productId, driverWeek] as const,
  opportunities: (params: OpportunitiesParams = {}) =>
    ['opportunities', params] as const,
  modelMetrics: ['model-metrics'] as const,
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
    mutationFn: (input: PlanInput) => api.fastPlan(input),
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

export function useDemandHeatmap() {
  return useQuery({
    queryKey: queryKeys.demandHeatmap,
    queryFn: ({ signal }) => api.demandHeatmap(signal),
  });
}
export function useItemForecast(
  productId: string | undefined,
  driverWeek?: string,
) {
  return useQuery({
    queryKey: queryKeys.itemForecast(productId ?? '', driverWeek),
    enabled: Boolean(productId),
    queryFn: ({ signal }) => api.itemForecast(productId!, driverWeek, signal),
  });
}
export function useOpportunities(params: OpportunitiesParams = {}) {
  return useQuery({
    queryKey: queryKeys.opportunities(params),
    queryFn: ({ signal }) => api.opportunities(params, signal),
  });
}
export function useModelMetrics() {
  return useQuery({
    queryKey: queryKeys.modelMetrics,
    queryFn: ({ signal }) => api.modelMetrics(signal),
  });
}
