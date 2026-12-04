import { format, isValid, parseISO } from 'date-fns';
import { formatINR, formatNumber } from './format';
import { riskProfiles } from './planning-preferences';
import { hasPrivateIdentity, useIdentity } from '@/api/identity';
import { create } from 'zustand';
import { z } from 'zod';
import type { MetaResponse, PlanResponse } from '@/api/types';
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
const summarySchema = z.object({
  budget: z.number(),
  risk_aversion: z.number(),
  mode: z.enum(['fast', 'exact']),
  created_at: z.string(),
  as_of: z.string().nullable(),
});
const entrySchema = z.object({
  id: z.string().min(1),
  label: z.string().optional(),
  dataset: datasetSchema.optional(),
  summary: summarySchema.optional(),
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
  entries: hasPrivateIdentity(useIdentity.getState()) ? [] : readPlanLibrary(),
}));

useIdentity.subscribe((next, previous) => {
  if (next.session !== previous.session)
    usePlanLibrary.setState({
      entries: hasPrivateIdentity(next) ? [] : readPlanLibrary(),
    });
});

function saveLibrary(entries: PlanLibraryEntry[]) {
  if (!hasPrivateIdentity(useIdentity.getState()))
    writePreference(planLibraryKey, JSON.stringify(entries));
  usePlanLibrary.setState({ entries });
}

/** Records a successful create or open, keeping labels and creation provenance. */
export function rememberPlan(
  plan: string | PlanResponse,
  dataset?: MetaResponse['dataset'],
) {
  const id = typeof plan === 'string' ? plan : plan.plan_id;
  const summary = typeof plan === 'string' ? undefined : summarizePlan(plan);
  const { entries } = usePlanLibrary.getState();
  const previous = entries.find((entry) => entry.id === id);
  const provenance = datasetSchema.safeParse(dataset).data;
  if (
    entries[0]?.id === id &&
    (!provenance || previous?.dataset) &&
    (!summary || JSON.stringify(summary) === JSON.stringify(previous?.summary))
  )
    return;
  saveLibrary(
    [
      {
        id,
        label: previous?.label,
        dataset: previous?.dataset ?? provenance,
        summary: summary ?? previous?.summary,
      },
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
    hasPrivateIdentity(useIdentity.getState()) ||
    removePreference(planLibraryKey)
  );
}

export function forgetPlan(id: string) {
  const { entries } = usePlanLibrary.getState();
  if (entries.some((entry) => entry.id === id))
    saveLibrary(entries.filter((entry) => entry.id !== id));
}

function summarizePlan(plan: PlanResponse): z.infer<typeof summarySchema> {
  return {
    budget: plan.request.budget,
    risk_aversion: plan.request.risk_aversion,
    mode: plan.request.mode,
    created_at: plan.created_at,
    as_of: plan.as_of,
  };
}

/** Formats saved and bookmarked plans, retaining a compact identifier for matching details. */
export function planLabel(
  id: string,
  entry?: PlanLibraryEntry,
  plan?: PlanResponse,
) {
  const name = entry?.label || 'Plan';
  const suffix = '#' + id.slice(0, 6);
  const summary = plan ? summarizePlan(plan) : entry?.summary;
  if (!summary) return name + ' ' + suffix;
  const profiles = Object.entries(riskProfiles);
  const closest = profiles.reduce((best, item) =>
    Math.abs(item[1] - summary.risk_aversion) <
    Math.abs(best[1] - summary.risk_aversion)
      ? item
      : best,
  );
  const risk =
    closest[1] === summary.risk_aversion
      ? closest[0]
      : closest[0] + ' (λ ' + formatNumber(summary.risk_aversion, 2) + ')';
  const created = parseISO(summary.created_at);
  return [
    name,
    formatINR(summary.budget, { compact: true }),
    risk,
    summary.mode === 'exact' ? 'Exact' : 'Fast',
    isValid(created) ? format(created, 'dd MMM, HH:mm') : undefined,
    suffix,
  ]
    .filter(Boolean)
    .join(' · ');
}
