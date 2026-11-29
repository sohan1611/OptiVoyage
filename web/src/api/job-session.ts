import { useState } from 'react';
import { z } from 'zod';
import type { JobAccepted } from './types';

const schema = z.object({
  accepted: z.object({
    job_id: z.string(),
    status_url: z.string(),
    events_url: z.string(),
  }),
  requestKey: z.string().optional(),
});

/** Retains the current submission in this tab across refreshes. */
export function useJobSession(kind: 'exact' | 'frontier' | 'backtest') {
  const key = 'optivoyage-job-' + kind;
  const [saved, setSaved] = useState(() => {
    try {
      return schema.parse(
        JSON.parse(window.sessionStorage.getItem(key) ?? 'null'),
      );
    } catch {
      return undefined;
    }
  });
  const remember = (accepted: JobAccepted, requestKey?: string) => {
    const value = { accepted, requestKey };
    setSaved(value);
    try {
      window.sessionStorage.setItem(key, JSON.stringify(value));
    } catch {
      // The current tab can still track the job while browser storage is blocked.
    }
  };
  return { ...saved, remember };
}
