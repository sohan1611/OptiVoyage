/** Browser preferences are optional: private mode and blocked storage remain usable. */
export function readPreference(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}
export function removePreference(key: string): boolean {
  try {
    window.localStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

export const demoResetEvent = 'optivoyage-demo-reset';
export const assistantStorageKey = 'optivoyage-assistant-conversation';
export const alertSnoozePrefix = 'optivoyage-alert-snoozes:';

export function writePreference(key: string, value: string): boolean {
  try {
    window.localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}
