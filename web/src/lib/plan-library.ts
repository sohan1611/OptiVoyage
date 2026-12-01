import { useIdentity } from '@/api/identity';
import { create } from 'zustand';
import { z } from 'zod';
import type { MetaResponse } from '@/api/types';
import { readPreference, removePreference, writePreference } from './storage';

export const planLibraryKey = 'optivoyage-plan-library';
export const planLibraryLimit = 20;

const datasetSchema = z.object({
  config_hash: z.string(),
  seed: z.number(),
  as_of: z.string(),
  preset: z.string(),
  source: z.string(),
  generated_at: z.string().optional(),
  simulated: z.boolean(),
});
const entrySchema = z.object({
  id: z.string().min(1),
  label: z.string().optional(),
  dataset: datasetSchema.optional(),
});
export type PlanLibraryEntry = z.infer<typeof entrySchema>;

export function readPlanLibrary(): PlanLibraryEntry[] {
  try {
    const saved: unknown = JSON.parse(readPreference(planLibraryKey) ?? '[]');
    if (!Array.isArray(saved)) return [];
    const unique = new Map<string, PlanLibraryEntry>();
    for (const item of saved) {
      const entry = entrySchema.safeParse(item);
      if (entry.success && !unique.has(entry.data.id))
        unique.set(entry.data.id, entry.data);
      if (unique.size === planLibraryLimit) break;
    }
    return [...unique.values()];
  } catch {
    return [];
  }
}

export const usePlanLibrary = create<{ entries: PlanLibraryEntry[] }>(() => ({
  entries: useIdentity.getState().mode === 'token' ? [] : readPlanLibrary(),
}));

useIdentity.subscribe((next, previous) => {
  if (next.session !== previous.session)
    usePlanLibrary.setState({
      entries: next.mode === 'token' ? [] : readPlanLibrary(),
    });
});

function saveLibrary(entries: PlanLibraryEntry[]) {
  if (useIdentity.getState().mode !== 'token')
    writePreference(planLibraryKey, JSON.stringify(entries));
  usePlanLibrary.setState({ entries });
}

/** Records a successful create or open, keeping labels and creation provenance. */
export function rememberPlan(id: string, dataset?: MetaResponse['dataset']) {
  const { entries } = usePlanLibrary.getState();
  const previous = entries.find((entry) => entry.id === id);
  const provenance = datasetSchema.safeParse(dataset).data;
  if (entries[0]?.id === id && (!provenance || previous?.dataset)) return;
  saveLibrary(
    [
      { id, label: previous?.label, dataset: previous?.dataset ?? provenance },
      ...entries.filter((entry) => entry.id !== id),
    ].slice(0, planLibraryLimit),
  );
}

export function labelPlan(id: string, label: string) {
  saveLibrary(
    usePlanLibrary
      .getState()
      .entries.map((entry) =>
        entry.id === id
          ? { ...entry, label: label.trim() || undefined }
          : entry,
      ),
  );
}

export function resetPlanLibrary() {
  usePlanLibrary.setState({ entries: [] });
  return (
    useIdentity.getState().mode === 'token' || removePreference(planLibraryKey)
  );
}

export function forgetPlan(id: string) {
  const { entries } = usePlanLibrary.getState();
  if (entries.some((entry) => entry.id === id))
    saveLibrary(entries.filter((entry) => entry.id !== id));
}
