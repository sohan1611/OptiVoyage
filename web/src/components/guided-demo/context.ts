import { createContext, useContext } from 'react';

export const guidedDemoStorageKey = 'optivoyage-guided-demo-v1';

export type TourOutcome = 'completed' | 'dismissed';

export const GuidedDemoContext = createContext<{
  active: boolean;
  settled: boolean;
  start: (opener: HTMLElement | null) => void;
  dismissOffer: () => void;
} | null>(null);

export const useGuidedDemo = () => useContext(GuidedDemoContext);
