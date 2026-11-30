const destinations = 'Why did this plan pick these destinations?';
const deadlines = 'Which purchases must happen first?';
const risk = 'What is the biggest risk in this plan?';
const benchmark = 'How does OptiVoyage compare with the newsvendor benchmark?';

export const starterQuestions: Record<string, readonly string[]> = {
  'command-center': [destinations, deadlines, risk],
  optimizer: [destinations, 'Which constraints are binding?'],
  compare: [
    'Which assumptions should I check before comparing these plans?',
    risk,
  ],
  opportunities: [
    'Which opportunities have the highest score?',
    'What drives the opportunity score?',
  ],
  demand: [
    'What does the forecast say about this travel week?',
    'How wide is the forecast range?',
  ],
  'model-lab': ['What does forecast uncertainty mean for buying?', risk],
  pricing: ['Should I buy now or wait for this travel week?', deadlines],
  risk: [risk, 'Where is spend most concentrated?'],
  'live-ops': ['Which open alerts need attention first?', risk],
  proof: [benchmark, 'How is the oracle benchmark calculated?'],
};
export const defaultStarterQuestions = [destinations, risk, benchmark];
