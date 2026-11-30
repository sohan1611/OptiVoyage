import { useCallback, useEffect } from 'react';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { create } from 'zustand';
import { useIdentity } from './identity';
import { usePlan } from './hooks';
import { rememberPlan } from '@/lib/plan-library';

type PlanningState = {
  budget: number | null;
  setBudget: (budget: number) => void;
};
export const usePlanningStore = create<PlanningState>((set) => ({
  budget: null,
  setBudget: (budget) => set({ budget }),
}));

useIdentity.subscribe((next, previous) => {
  if (next.session !== previous.session)
    usePlanningStore.setState({ budget: null });
});

/** Reads the active plan from navigation. The store keeps the editable working budget. */
export function useSelectedPlan() {
  const id = useSearch({ strict: false, select: (search) => search.plan });
  const navigate = useNavigate();
  const query = usePlan(id);
  const setBudget = usePlanningStore((state) => state.setBudget);
  const budget = query.data?.request.budget;
  const opened = query.error ? undefined : query.data?.plan_id;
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
  return { id, query, select };
}
