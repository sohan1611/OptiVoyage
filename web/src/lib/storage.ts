/** Browser preferences are optional: private mode and blocked storage remain usable. */
export function readPreference(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}
export function writePreference(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* Preferences are best effort when the browser denies storage. */
  }
}
