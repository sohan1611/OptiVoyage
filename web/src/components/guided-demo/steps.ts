type TourRoute =
  | '/app/command-center'
  | '/app/opportunities'
  | '/app/optimizer'
  | '/app/risk'
  | '/app/live-ops';

export type GuidedStep = {
  route: TourRoute;
  target: string;
  title: string;
  description: string;
};

export const guidedSteps: readonly GuidedStep[] = [
  {
    route: '/app/command-center',
    target: 'main h1',
    title: 'Welcome to OptiVoyage',
    description:
      'Follow a buying decision from discovery to simulated operations. You can work on the page while the guide is open, and leave at any time.',
  },
  {
    route: '/app/command-center',
    target: '[data-guided-demo="plan-summary"]:not([aria-busy="true"])',
    title: 'Review the buying plan',
    description:
      'Start with spend against the budget, expected profit, and sell-through. The buy plan below lists the inventory and the reasons for each recommendation.',
  },
  {
    route: '/app/opportunities',
    target: '[data-guided-demo="ranked-opportunities"]',
    title: 'Find inventory to shortlist',
    description:
      'Use the ranked table to compare offers, then shortlist the ones you want to evaluate together in Optimizer Studio.',
  },
  {
    route: '/app/optimizer',
    target: '[data-guided-demo="planning-controls"]',
    title: 'Balance profit and downside',
    description:
      'Set the budget, risk appetite, and concentration limits. Use the efficient frontier to compare potential returns with downside risk.',
  },
  {
    route: '/app/risk',
    target: '[data-guided-demo="stress-tests"]',
    title: 'Stress-test the selected plan',
    description:
      'Choose a shock, then run the simulation to see how weaker demand or changing prices could affect the plan’s profit and unsold inventory.',
  },
  {
    route: '/app/live-ops',
    target: '[data-guided-demo="session-controls"]',
    title: 'Advance a simulated week',
    description:
      'If your role allows it, start a session and advance one week. Review booking pickup, inventory alerts, and the ledger as the session progresses.',
  },
  {
    route: '/app/live-ops',
    target: 'main h1',
    title: 'Continue exploring',
    description:
      'Keep exploring the workspace, or reopen Help & methodology to restart the guided demo.',
  },
];
