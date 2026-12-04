import { mockPlan } from './fixtures';
import { plans } from './optimizer-fixtures';
import { setupWorker } from 'msw/browser';
import { createHandlers } from './handlers';
const savedPlan = {
  ...mockPlan({ budget: 50_000_000 }),
  plan_id: 'mock-saved-plan',
};
plans.set(savedPlan.plan_id, savedPlan);

export const worker = setupWorker(...createHandlers(true));
