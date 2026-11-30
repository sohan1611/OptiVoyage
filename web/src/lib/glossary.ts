export const glossary = [
  [
    'CVaR',
    /\bCVaR/i,
    'Conditional value at risk is average loss in the tail. At 95% confidence it averages the worst 5% of outcomes. Negative loss means a profit in the tail.',
  ],
  [
    'Worst-5% profit',
    /worst[ -]5%/i,
    'Average profit across the lowest 5% of simulated outcomes. Higher values indicate less downside.',
  ],
  [
    'WAPE',
    /\bWAPE\b/i,
    'Weighted absolute percentage error. It divides total absolute forecast error by total actual demand. Lower is better.',
  ],
  [
    'P10, P50 and P90',
    /\bP(?:10|50|90)\b/i,
    'Forecast percentiles. P10, P50 and P90 are the levels at or below which 10%, 50% and 90% of modeled outcomes fall. P50 is the median.',
  ],
  [
    'Oracle',
    /\boracle\b/i,
    'A hindsight benchmark that uses future demand when making buy decisions. It cannot be deployed.',
  ],
  [
    'Sell-through probability',
    /sell-through probability/i,
    'Modeled probability of selling the full recommended quantity.',
  ],
  [
    'Sell-through',
    /sell-through/i,
    'Share of inventory sold. Expected sell-through uses projected sales.',
  ],
  [
    'ROI',
    /\bROI\b/i,
    'Return on investment. Profit as a percentage of inventory spend. It is undefined when nothing is bought.',
  ],
  [
    'Risk-adjusted profit',
    /risk-adjusted (profit|returns)/i,
    'Expected profit minus a downside-risk penalty. A higher risk-aversion setting puts more weight on downside.',
  ],
  [
    'Demand unconstraining',
    /unconstrain/i,
    'Estimates demand missed when inventory sold out. It helps forecast how much could have sold if more units had been available.',
  ],
] as const;
