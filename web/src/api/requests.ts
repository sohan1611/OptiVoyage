import type {
  FrontierInput,
  FrontierRequest,
  PlanInput,
  PlanRequest,
} from './types';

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
    include_offer_ids: input.include_offer_ids ?? null,
    exclude_offer_ids: input.exclude_offer_ids ?? null,
    locked_quantities: input.locked_quantities ?? null,
  };
}

export function toFrontierRequest(input: FrontierInput): FrontierRequest {
  const common = toPlanRequest(input);
  return {
    budget: common.budget,
    alpha: common.alpha,
    max_destination_share: common.max_destination_share,
    max_supplier_share: common.max_supplier_share,
    destination_ids: common.destination_ids,
    kinds: common.kinds,
    horizon_start: common.horizon_start,
    horizon_end: common.horizon_end,
    include_offer_ids: common.include_offer_ids,
    exclude_offer_ids: common.exclude_offer_ids,
    locked_quantities: common.locked_quantities,
    risk_aversions: input.risk_aversions ?? [0, 0.1, 0.25, 0.5, 1, 2],
    budget_multipliers: input.budget_multipliers ?? null,
  };
}
