import { useCallback, useEffect, useSyncExternalStore } from 'react';
import {
  notifyManager,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { usePermission } from './identity-hooks';
import { api } from './client';
import { queryKeys, useMeta } from './hooks';
import { newPlanDefaults } from '@/lib/planning-preferences';
import { useFastPlan } from './optimizer-hooks';
import {
  cachedPlanMissing,
  recheckMissingPlan,
  usePlanningStore,
  useSelectedPlan,
} from './planning-store';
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
              query.state.data &&
              !cachedPlanMissing(
                client,
                (query.state.data as PlanResponse).plan_id,
              ),
          )
          .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt)
          .map((query) => [query.queryKey, query.state.dataUpdatedAt]),
      ),
    [cache, client],
  );
  const serialized = useSyncExternalStore(subscribe, snapshot, snapshot);
  const entries = JSON.parse(serialized) as [readonly unknown[], number][];
  const unique = new Map<string, PlanResponse>();
  for (const [key] of entries) {
    const plan = client.getQueryData<PlanResponse>(key);
    if (plan && !unique.has(plan.plan_id)) unique.set(plan.plan_id, plan);
  }
  const { id, query, select, missing } = useSelectedPlan();
  const plans = [...unique.values()];
  const metadata = useMeta();
  const budget = usePlanningStore((state) => state.budget);
  const planWrite = usePermission('plan:write');
  const fast = useFastPlan(
    newPlanDefaults(metadata.data?.default_budget ?? 50_000_000, budget),
    planWrite.allowed &&
      enabled &&
      !id &&
      plans.length === 0 &&
      Boolean(metadata.data),
  );
  const plan = id ? (query.data ?? unique.get(id)) : plans[0];
  const error = id ? query.error : plan ? null : (metadata.error ?? fast.error);
  useEffect(() => {
    if (!enabled || id || !plan) return;
    const key = queryKeys.plan(plan.plan_id);
    if (!client.getQueryData(key)) client.setQueryData(key, plan);
    select(plan.plan_id, true);
  }, [enabled, id, plan, select, client]);

  return {
    id,
    missing,
    plan: missing ? undefined : plan,
    plans,
    select,
    planCreationBlocked: !id && !plan ? planWrite.reason : undefined,
    error: missing ? null : error,
    retry: () => {
      if (id) void query.refetch();
      else if (metadata.data && planWrite.allowed) void fast.refetch();
      else void metadata.refetch();
    },
  };
}

export function useSimulateRisk() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: RiskRequest) => api.simulateRisk(request),
    onError: (error, request) =>
      recheckMissingPlan(client, request.plan_id, error),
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
