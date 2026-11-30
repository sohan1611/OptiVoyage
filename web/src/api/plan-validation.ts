import { ApiError } from './client';
import type { PlanRequest } from './types';

const planFields = [
  'budget',
  'risk_aversion',
  'alpha',
  'max_destination_share',
  'max_supplier_share',
  'destination_ids',
  'kinds',
  'horizon_start',
  'horizon_end',
  'include_offer_ids',
  'exclude_offer_ids',
  'locked_quantities',
] as const satisfies readonly (keyof PlanRequest)[];
export type PlanField = (typeof planFields)[number];
export type PlanFieldErrors = Partial<Record<PlanField, string>>;

/** Maps structured API validation issues, falling back to field names in plain details. */
export function planFieldErrors(error: unknown): PlanFieldErrors {
  if (!(error instanceof ApiError) || error.status !== 422) return {};
  const fields: PlanFieldErrors = {};
  for (const entry of error.issues) {
    if (typeof entry !== 'object' || entry === null) continue;
    const location =
      'loc' in entry && Array.isArray(entry.loc) ? entry.loc : [];
    const field = planFields.find((name) => location.includes(name));
    if (field && 'msg' in entry && typeof entry.msg === 'string')
      fields[field] = entry.msg;
  }
  const detail = error.detail;
  if (detail) {
    const mentioned = planFields.filter((field) =>
      new RegExp(`\\b${field}\\b`, 'i').test(detail),
    );
    const leading = mentioned.find((field) =>
      detail.trimStart().startsWith(field),
    );
    const field =
      leading ?? (mentioned.length === 1 ? mentioned[0] : undefined);
    if (field && !fields[field]) fields[field] = detail;
  }
  return fields;
}
