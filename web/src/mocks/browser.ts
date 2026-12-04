import { mockPlan } from './fixtures';
import { plans } from './optimizer-fixtures';
import { setupWorker } from 'msw/browser';
import { createHandlers } from './handlers';
const savedPlan = {
  ...mockPlan({ budget: 50_000_000 }),
  plan_id: 'mock-saved-plan',
};
plans.set(savedPlan.plan_id, savedPlan);
plans.set('mock-risk-plan', {
  ...mockPlan({ budget: 50_000_000, risk_aversion: 1 }),
  plan_id: 'mock-risk-plan',
});

export const worker = setupWorker(...createHandlers(true));
