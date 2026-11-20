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
