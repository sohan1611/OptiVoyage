import { create } from 'zustand';

type PlanningState = {
  budget: number | null;
  setBudget: (budget: number) => void;
};
export const usePlanningStore = create<PlanningState>((set) => ({
  budget: null,
  setBudget: (budget) => set({ budget }),
}));
