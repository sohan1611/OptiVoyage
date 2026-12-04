import { useCallback, useEffect } from 'react';
import { useNavigate, useRouter, useSearch } from '@tanstack/react-router';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { create } from 'zustand';
import { useIdentity } from './identity';
import { queryKeys, usePlan } from './hooks';
import type { PlanResponse } from './types';
import { toast } from 'sonner';
import { ApiError } from './client';
import { forgetPlan, rememberPlan } from '@/lib/plan-library';

const missingPlanNotice = 'missing-plan';

type PlanningState = {
  budget: number | null;
  draft: { planId: string; text: string } | null;
  setDraft: (draft: PlanningState['draft']) => void;
  setBudget: (budget: number) => void;
};
export const usePlanningStore = create<PlanningState>((set) => ({
  budget: null,
  draft: null,
  setDraft: (draft) => set({ draft }),
  setBudget: (budget) => set({ budget }),
}));

useIdentity.subscribe((next, previous) => {
  if (next.session !== previous.session)
    usePlanningStore.setState({ budget: null, draft: null });
});

export const isMissingPlan = (error: unknown) =>
  error instanceof ApiError && error.status === 404;

export function cachedPlanMissing(client: QueryClient, id: string) {
  return isMissingPlan(client.getQueryState(queryKeys.plan(id))?.error);
}

/** Recheck a plan when an action reports its ID is no longer available. */
export function recheckMissingPlan(
  client: QueryClient,
  id: string,
  error: unknown,
) {
  if (isMissingPlan(error))
    return client.invalidateQueries({
      queryKey: queryKeys.plan(id),
      exact: true,
    });
}

/** Forgets a plan after a 404 and revalidates estimates that still reference it. */
export function useMissingPlan(id: string | undefined, error: unknown) {
  const client = useQueryClient();
  const missing = Boolean(id && isMissingPlan(error));
  useEffect(() => {
    if (!missing || !id) return;
    forgetPlan(id);
    if (usePlanningStore.getState().draft?.planId === id)
      usePlanningStore.getState().setDraft(null);
    toast.info('That plan is no longer on the server', {
      id: missingPlanNotice,
      description: 'Demo storage can reset when the server restarts.',
    });
    void client.invalidateQueries(
      {
        predicate: (query) =>
          query.queryKey[0] === 'fast-plan' &&
          !query.state.isInvalidated &&
          (query.state.data as PlanResponse | undefined)?.plan_id === id,
      },
      { cancelRefetch: false },
    );
  }, [missing, id, client]);
  return missing;
}

/** Clears the matching URL selection when a plan-dependent request returns a 404. */
export function useSelectedPlanRecovery(
  id: string | undefined,
  error: unknown,
) {
  const navigate = useNavigate();
  const router = useRouter();
  const missing = useMissingPlan(id, error);
  useEffect(() => {
    if (!missing || router.state.location.search.plan !== id) return;
    void navigate({
      to: '.',
      search: (search) => ({
        ...search,
        plan: search.plan === id ? undefined : search.plan,
      }),
      replace: true,
    });
  }, [missing, id, navigate, router]);
  return missing;
}

/** Reads the active plan from navigation. The store keeps the applied budget for planning defaults. */
export function useSelectedPlan() {
  const id = useSearch({ strict: false, select: (search) => search.plan });
  const navigate = useNavigate();
  const query = usePlan(id);
  const setBudget = usePlanningStore((state) => state.setBudget);
  const missing = useSelectedPlanRecovery(id, query.error);
  const budget = missing ? undefined : query.data?.request.budget;
  const opened = query.error ? undefined : query.data;
  useEffect(() => {
    if (opened) rememberPlan(opened);
  }, [opened]);
  useEffect(() => {
    if (budget !== undefined) setBudget(budget);
  }, [budget, setBudget]);
  const select = useCallback(
    (plan: string, replace = false) =>
      void navigate({
        to: '.',
        search: (search) => ({ ...search, plan }),
        replace,
      }),
    [navigate],
  );
  return { id, query, select, missing };
}
