export const decisions = [
  {
    title: 'Which destinations will boom',
    answer: 'demand distributions per destination × week',
  },
  {
    title: 'Which hotels and flights to buy',
    answer: 'ranked candidates with reason codes',
  },
  { title: 'When to buy', answer: 'a buy-now-vs-wait signal and buy-by date' },
  {
    title: 'How many rooms and seats',
    answer: 'quantities in contract lots within budget and caps',
  },
  {
    title: 'What to do with unsold stock',
    answer: 'release-back, resale and markdown actions from the live-ops loop',
  },
] as const;

type ProofMetric = Readonly<{
  id: string;
  label: string;
  value: string;
}>;

export const proofMetrics: readonly ProofMetric[] = [
  {
    id: 'forecast',
    label: 'Forecast accuracy vs seasonal naive',
    value: 'Results publishing with the prototype',
  },
  {
    id: 'profit',
    label: 'Profit vs last-year baseline',
    value: 'Results publishing with the prototype',
  },
  {
    id: 'tail-risk',
    label: 'Tail risk (CVaR₉₅)',
    value: 'Results publishing with the prototype',
  },
  {
    id: 'oracle',
    label: 'Share of oracle profit',
    value: 'Results publishing with the prototype',
  },
];

export const stack = [
  'Python',
  'LightGBM',
  'Prophet',
  'HiGHS/OR-Tools',
  'FastAPI',
  'React',
  'Postgres',
  'Docker',
] as const;

export const team = [
  { name: 'Sohan Mandal', initials: 'SM', role: 'ML & optimization' },
  { name: 'Arkadyuti Kumar', initials: 'AK', role: 'Forecasting' },
  { name: 'Samanway Chowdhury', initials: 'SC', role: 'Backend & data' },
  { name: 'Soumyaraj Nandy', initials: 'SN', role: 'Frontend & experience' },
] as const;
