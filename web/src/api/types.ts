import type { components, operations } from './schema';
export type PlanResponse = components['schemas']['PlanResponse'];
export type PlanLine = components['schemas']['PlanLine'];
export type PlanRequest = components['schemas']['PlanRequest'];
export type MetaResponse = components['schemas']['MetaResponse'];
export type Destination = components['schemas']['Destination'];
export type Product = components['schemas']['Product'];
export type Problem = components['schemas']['Problem'];
export type ProductsParams = NonNullable<
  operations['listProducts']['parameters']['query']
>;

// openapi-typescript emits defaulted fields as required; callers may omit them.
export type PlanInput = Pick<PlanRequest, 'budget'> &
  Partial<Omit<PlanRequest, 'budget'>>;
export type DemandHeatmap = components['schemas']['DemandHeatmap'];
export type ItemForecast = components['schemas']['ItemForecast'];
export type OpportunityPage = components['schemas']['OpportunityPage'];
export type ModelMetrics = components['schemas']['ModelMetrics'];
export type OpportunitiesParams = NonNullable<
  operations['listOpportunities']['parameters']['query']
>;

export type Job = components['schemas']['Job'];
export type JobAccepted = components['schemas']['JobAccepted'];
export type JobEvent = components['schemas']['JobEvent'];
export type Frontier = components['schemas']['Frontier'];
export type FrontierRequest = components['schemas']['FrontierRequest'];
export type FrontierInput = Pick<FrontierRequest, 'budget'> &
  Partial<Omit<FrontierRequest, 'budget'>>;
export type RiskRequest = components['schemas']['RiskRequest'];
export type RiskReport = components['schemas']['RiskReport'];
export type StressTest = components['schemas']['StressTest'];
export type PricingCurve = components['schemas']['PricingCurve'];
export type TimingAnalysis = components['schemas']['TimingAnalysis'];
export type BacktestRequest = components['schemas']['BacktestRequest'];
export type BacktestInput = Pick<BacktestRequest, 'budget' | 'seed'> &
  Partial<Omit<BacktestRequest, 'budget' | 'seed'>>;
export type BacktestReport = components['schemas']['BacktestReport'];
export type BacktestSummary = components['schemas']['BacktestSummary'];
export type StrategyId = components['schemas']['StrategyId'];
export type SimSessionRequest = components['schemas']['SimSessionRequest'];
export type SimSession = components['schemas']['SimSession'];
export type SimAlert = components['schemas']['SimAlert'];
export type SimActionRequest = components['schemas']['SimActionRequest'];
export type SimActionResult = components['schemas']['SimActionResult'];
export type SimEvent = components['schemas']['SimEvent'];
export type PickupSeries = components['schemas']['PickupSeries'];
