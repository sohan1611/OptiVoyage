import { useCallback, useSyncExternalStore } from 'react';
import {
  notifyManager,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { api } from './client';
import { useMeta } from './hooks';
import { useFastPlan } from './optimizer-hooks';
import { usePlanningStore } from './planning-store';
import type { PlanResponse, RiskRequest } from './types';

export const analysisKeys = {
  stressTests: ['stress-tests'] as const,
  pricing: (product: string, week: string) =>
    ['pricing', product, week] as const,
  timing: (product: string, week: string) => ['timing', product, week] as const,
};

/** Shares cached fast and exact plans, newest first, creating a current-budget estimate only when none exist. */
export function useAnalysisPlans(enabled = true) {
  const client = useQueryClient();
  const cache = client.getQueryCache();
  const subscribe = useCallback(
    (notify: () => void) => cache.subscribe(notifyManager.batchCalls(notify)),
    [cache],
  );
  const snapshot = useCallback(
    () =>
      JSON.stringify(
        cache
          .getAll()
          .filter(
            (query) =>
              ['plan', 'fast-plan'].includes(String(query.queryKey[0])) &&
              query.state.data,
          )
          .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt)
          .map((query) => [query.queryKey, query.state.dataUpdatedAt]),
      ),
    [cache],
  );
  const serialized = useSyncExternalStore(subscribe, snapshot, snapshot);
  const entries = JSON.parse(serialized) as [readonly unknown[], number][];
  const unique = new Map<string, PlanResponse>();
  for (const [key] of entries) {
    const plan = client.getQueryData<PlanResponse>(key);
    if (plan && !unique.has(plan.plan_id)) unique.set(plan.plan_id, plan);
  }
  const plans = [...unique.values()];
  const metadata = useMeta();
  const budget = usePlanningStore((state) => state.budget);
  const fast = useFastPlan(
    { budget: budget ?? metadata.data?.default_budget ?? 50_000_000 },
    enabled && plans.length === 0 && Boolean(metadata.data),
  );
  return {
    plans,
    error: plans.length ? null : (metadata.error ?? fast.error),
    retry: () => {
      if (metadata.data) void fast.refetch();
      else void metadata.refetch();
    },
  };
}

export function useSimulateRisk() {
  return useMutation({
    mutationFn: (request: RiskRequest) => api.simulateRisk(request),
  });
}
export function useStressTests() {
  return useQuery({
    queryKey: analysisKeys.stressTests,
    queryFn: ({ signal }) => api.stressTests(signal),
  });
}
export function usePricingCurve(product: string, week: string) {
  return useQuery({
    queryKey: analysisKeys.pricing(product, week),
    enabled: Boolean(product && week),
    queryFn: ({ signal }) => api.pricingCurve(product, week, signal),
  });
}
export function useTimingAnalysis(product: string, week: string) {
  return useQuery({
    queryKey: analysisKeys.timing(product, week),
    enabled: Boolean(product && week),
    queryFn: ({ signal }) => api.timingAnalysis(product, week, signal),
  });
}
