export const expectedUnsoldCostLabel = 'Expected unsold inventory cost';
export const tailLossLabel = 'Tail loss (CVaR₉₅)';

export const demandProvenanceTerms = [
  [
    'Observed net bookings',
    /observed net bookings/i,
    'Accepted bookings minus cancellations recorded by the observation cutoff.',
  ],
  [
    'Reconstructed demand',
    /reconstructed demand/i,
    'Training estimate of total demand for completed stays, including demand missed when inventory sold out.',
  ],
  [
    'Censoring correction',
    /censoring correct/i,
    'Marks completed weeks where the model adjusted demand upward to account for sales lost to a sell-out.',
  ],
  [
    'On-books inventory',
    /on-books inventory/i,
    'Net units already booked by the observation cutoff, with a minimum of zero for remaining-demand calculations.',
  ],
  [
    'Remaining demand',
    /remaining demand/i,
    'Additional net bookings forecast after the cutoff. P10–P90 shows the modeled range and P50 is the median.',
  ],
  [
    'Booking pickup',
    /booking pickup/i,
    'Cumulative net bookings as travel approaches. The historical average compares the same product at the same lead time.',
  ],
  [
    'Cancellation rate',
    /cancellation rate/i,
    'Cancelled units divided by accepted units across completed stays for the same product.',
  ],
] as const;

export const glossary = [
  ...demandProvenanceTerms,
  [
    'Weekly decision clock',
    /weekly decision clock/i,
    'An expiry Monday marks a quote’s last decision week. You can place an order through Sunday of that week. Due this week covers the next six days.',
  ],
  [
    'Artifact built',
    /artifact built/i,
    'The build time can follow the data cutoff. The model uses data through the training data date.',
  ],
  [
    expectedUnsoldCostLabel,
    /expected unsold inventory cost/i,
    'Acquisition cost of units the plan expects to leave unsold, after any modeled recovery. It is an average inventory cost across outcomes.',
  ],
  [
    'CVaR',
    /\bCVaR/i,
    'Average loss across the worst 5% of modeled outcomes. Loss is negative profit, so positive values mean a loss and negative values mean a profit in the tail.',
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
