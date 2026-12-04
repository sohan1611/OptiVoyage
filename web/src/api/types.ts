import type { components, operations } from './schema';
export type Me = components['schemas']['Me'];
export type AccountsCapability = components['schemas']['AccountsCapability'];
export type AccountSession = components['schemas']['AccountSession'];
export type Credentials = components['schemas']['Credentials'];
export type PasswordChange = components['schemas']['PasswordChange'];
export type UserAccount = components['schemas']['UserAccount'];
export type Role = Me['role'];
export type PurchaseOrder = components['schemas']['PurchaseOrder'];
export type OrderState = components['schemas']['OrderState'];
export type CalendarKind = components['schemas']['CalendarKind'];
export type CalendarItem = components['schemas']['CalendarItem'];
export type ProcurementCalendar = components['schemas']['ProcurementCalendar'];
export type CalendarParams = NonNullable<
  operations['getProcurementCalendar']['parameters']['query']
>;
export type PlanFinancials = components['schemas']['PlanFinancials'];
export type PlanReportFormat = 'pdf' | 'xlsx';
export type OrdersParams = NonNullable<
  operations['listOrders']['parameters']['query']
>;
export type OrderTransition = components['schemas']['OrderTransition'];
export type OrderAction = 'submit' | 'approve' | 'reject' | 'cancel';
export type AuditTrail = components['schemas']['AuditTrail'];
export type AssistantContext = components['schemas']['AssistantContext'];
export type AssistantMessage = components['schemas']['AssistantMessage'];
export type AssistantRequest = components['schemas']['AssistantRequest'];
export type AssistantResponse = components['schemas']['AssistantResponse'];
export type PlanResponse = components['schemas']['PlanResponse'];
export type ConstraintDiagnostic =
  components['schemas']['ConstraintDiagnostic'];
export type ExcludedOffer = components['schemas']['ExcludedOffer'];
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
export type SupplierScorecard = components['schemas']['SupplierScorecard'];
export type SupplierParams = NonNullable<
  operations['listSuppliers']['parameters']['query']
>;
export type InventoryLedger = components['schemas']['InventoryLedger'];
export type ProductKind = components['schemas']['ProductKind'];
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
export type SolverInfo = components['schemas']['SolverInfo'];
export type Capability = components['schemas']['Capability'];
export type BuildInfo = components['schemas']['BuildInfo'];
export type ActionDeltas = components['schemas']['ActionDeltas'];
/** Capability keys published by `/meta` for profiles that restrict computation. */
export type CapabilityKey =
  | 'assistant'
  | 'custom_frontier'
  | 'fresh_backtest'
  | 'stress_tests'
  | 'oversized_risk'
  | 'unbaked_explanations'
  | 'unbaked_explanation_weeks'
  | 'concurrent_compute'
  | 'import_publish';
export type ImportSchema = components['schemas']['ImportSchema'];
export type ImportTable = components['schemas']['ImportTable'];
export type ImportColumn = components['schemas']['ImportColumn'];
export type ImportPlan = components['schemas']['ImportPlan'];
export type ImportTableMapping = components['schemas']['ImportTableMapping'];
export type ImportPreview = components['schemas']['ImportPreview'];
export type ImportFilePreview = components['schemas']['ImportFilePreview'];
export type ImportValidation = components['schemas']['ImportValidation'];
export type ImportIssue = components['schemas']['ImportIssue'];
export type ImportedDataset = components['schemas']['ImportedDataset'];
export type ImportedDatasetList = components['schemas']['ImportedDatasetList'];
// Defaulted action fields may be omitted by callers.
export type SimActionInput = Pick<
  SimActionRequest,
  'alert_id' | 'action' | 'parameters'
> &
  Partial<Omit<SimActionRequest, 'alert_id' | 'action' | 'parameters'>>;
/** A job acknowledgement plus whether it attached to an equivalent running job. */
export type SubmittedJob = JobAccepted & { attached: boolean };

export type DeadlineStatus = components['schemas']['DeadlineStatus'];
export type ModelInfo = components['schemas']['ModelInfo'];
