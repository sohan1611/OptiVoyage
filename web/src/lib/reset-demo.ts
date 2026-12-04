import { usePlanningStore } from '@/api/planning-store';
import { resetPlanLibrary } from './plan-library';
import { resetPlanningPreferences } from './planning-preferences';
import {
  alertSnoozePrefix,
  assistantStorageKey,
  demoResetEvent,
} from './storage';

export function resetDemoData(): boolean {
  const preferences = resetPlanningPreferences();
  const library = resetPlanLibrary();
  usePlanningStore.setState({ budget: null, draft: null });
  let session = true;
  try {
    const keys = Array.from({ length: sessionStorage.length }, (_, index) =>
      sessionStorage.key(index),
    );
    for (const key of keys) {
      if (
        key &&
        (key === assistantStorageKey || key.startsWith(alertSnoozePrefix))
      )
        sessionStorage.removeItem(key);
    }
  } catch {
    session = false;
  }
  window.dispatchEvent(new Event(demoResetEvent));
  return preferences && library && session;
}
