import type { PlanInput, PlanRequest } from './types';

/** Applies the OpenAPI request defaults before sending a fully typed request. */
export function toPlanRequest(input: PlanInput): PlanRequest {
  return {
    budget: input.budget,
    mode: input.mode ?? 'fast',
    risk_aversion: input.risk_aversion ?? 0.5,
    alpha: input.alpha ?? 0.95,
    max_destination_share: input.max_destination_share ?? 0.25,
    max_supplier_share: input.max_supplier_share ?? 0.2,
    destination_ids: input.destination_ids ?? null,
    kinds: input.kinds ?? null,
    horizon_start: input.horizon_start ?? null,
    horizon_end: input.horizon_end ?? null,
  };
}
