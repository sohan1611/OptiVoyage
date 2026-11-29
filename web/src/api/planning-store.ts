import { useCallback, useEffect } from 'react';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { create } from 'zustand';
import { usePlan } from './hooks';

type PlanningState = {
  budget: number | null;
  setBudget: (budget: number) => void;
};
export const usePlanningStore = create<PlanningState>((set) => ({
  budget: null,
  setBudget: (budget) => set({ budget }),
}));

/** Reads the active plan from navigation. The store keeps the editable working budget. */
export function useSelectedPlan() {
  const id = useSearch({ strict: false, select: (search) => search.plan });
  const navigate = useNavigate();
  const query = usePlan(id);
  const setBudget = usePlanningStore((state) => state.setBudget);
  const budget = query.data?.request.budget;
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
