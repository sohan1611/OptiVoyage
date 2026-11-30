import { useSyncExternalStore } from 'react';
import { z } from 'zod';
import { readPreference, removePreference, writePreference } from './storage';

export const MIN_BUDGET = 5_000_000;
export const MAX_BUDGET = 250_000_000;
export const riskProfiles = {
  'Profit-seeking': 0.1,
  Balanced: 0.5,
  'Risk-averse': 1,
} as const;

const schema = z.object({
  budget: z.number().min(MIN_BUDGET).max(MAX_BUDGET).nullable(),
  risk_profile: z.enum(['Profit-seeking', 'Balanced', 'Risk-averse']),
  max_destination_share: z.number().min(0.05).max(1),
  max_supplier_share: z.number().min(0.05).max(1),
  number_display: z.enum(['compact', 'raw']),
});
export type PlanningPreferences = z.infer<typeof schema>;

export const builtInPreferences: PlanningPreferences = {
  budget: null,
  risk_profile: 'Balanced',
  max_destination_share: 0.25,
  max_supplier_share: 0.2,
  number_display: 'compact',
};

const key = 'optivoyage-planning-preferences';
function loadPreferences(): PlanningPreferences {
  try {
    const result = schema.safeParse(JSON.parse(readPreference(key) ?? 'null'));
    return result.success ? result.data : builtInPreferences;
  } catch {
    return builtInPreferences;
  }
}

let preferences = loadPreferences();
const listeners = new Set<() => void>();

function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

export function usePlanningPreferences() {
  return useSyncExternalStore(
    subscribe,
    planningPreferences,
    planningPreferences,
  );
}

export function planningPreferences() {
  return preferences;
}

export function savePlanningPreferences(value: PlanningPreferences) {
  preferences = schema.parse(value);
  listeners.forEach((notify) => notify());
  return writePreference(key, JSON.stringify(preferences));
}

export function resetPlanningPreferences() {
  preferences = builtInPreferences;
  listeners.forEach((notify) => notify());
  return removePreference(key);
}

/** Returns defaults for a new plan, using the server’s budget when no browser override is set. */
export function newPlanDefaults(
  serverBudget: number,
  workingBudget?: number | null,
) {
  return {
    budget: preferences.budget ?? workingBudget ?? serverBudget,
    risk_aversion: riskProfiles[preferences.risk_profile],
    max_destination_share: preferences.max_destination_share,
    max_supplier_share: preferences.max_supplier_share,
  };
}
