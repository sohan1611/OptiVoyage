import { useCallback, useEffect, useRef, useState } from 'react';
import { Outlet, useLocation, useNavigate } from '@tanstack/react-router';
import { readPreference, writePreference } from '@/lib/storage';
import { Button } from '@/components/ui/button';
import {
  GuidedDemoContext,
  guidedDemoStorageKey,
  useGuidedDemo,
  type TourOutcome,
} from './context';
import { GuidedStepPanel } from './step-panel';
import { guidedSteps } from './steps';

export function GuidedDemoRoot() {
  const [index, setIndex] = useState<number>();
  const [settled, setSettled] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const navigate = useNavigate();
  const pathname = useLocation({ select: (location) => location.pathname });
  const currentStep = index === undefined ? undefined : guidedSteps[index];
  const go = (next: number) => {
    const step = guidedSteps[next];
    if (!step) return;
    setIndex(next);
    if (pathname !== step.route) void navigate({ to: step.route });
  };
  const finish = useCallback((outcome: TourOutcome) => {
    writePreference(guidedDemoStorageKey, outcome);
    setSettled(true);
    setIndex(undefined);
    const previous = opener.current;
    opener.current = null;
    window.requestAnimationFrame(() => {
      if (previous?.isConnected) previous.focus({ preventScroll: true });
      if (!previous || document.activeElement !== previous) {
        const fallback =
          document.querySelector<HTMLElement>(
            '#main-content [data-guided-demo-launch]',
          ) ?? document.getElementById('main-content');
        fallback?.focus({ preventScroll: true });
      }
    });
  }, []);
  const active = Boolean(currentStep);
  useEffect(() => {
    if (!active) return;
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.defaultPrevented) {
        finish('dismissed');
      }
    };
    window.addEventListener('keydown', handleEscape);
    return () => window.removeEventListener('keydown', handleEscape);
  }, [active, finish]);

  return (
    <GuidedDemoContext.Provider
      value={{
        active,
        settled,
        start: (trigger) => {
          opener.current = trigger;
          go(0);
        },
        dismissOffer: () => finish('dismissed'),
      }}
    >
      <Outlet />
      {currentStep && index !== undefined && (
        <GuidedStepPanel
          step={currentStep}
          number={index + 1}
          routeReady={pathname === currentStep.route}
          onBack={() => go(index - 1)}
          onNext={() => {
            if (index + 1 === guidedSteps.length) finish('completed');
            else go(index + 1);
          }}
          onDismiss={() => finish('dismissed')}
        />
      )}
    </GuidedDemoContext.Provider>
  );
}

export function GuidedDemoButton({ size = 'sm' }: { size?: 'sm' | 'lg' }) {
  const tour = useGuidedDemo();
  if (!tour) return null;
  return (
    <Button
      size={size}
      variant="outline"
      data-guided-demo-launch
      onClick={(event) => tour.start(event.currentTarget)}
    >
      Try guided demo
    </Button>
  );
}

export function GuidedDemoOffer() {
  const tour = useGuidedDemo();
  const [eligible] = useState(() => {
    const setting: unknown = import.meta.env.VITE_GUIDED_DEMO_AUTO_OFFER;
    return (
      (setting === 'true' ||
        (setting !== 'false' && import.meta.env.MODE !== 'test')) &&
      readPreference(guidedDemoStorageKey) === null
    );
  });
  const visible = Boolean(tour && !tour.active && !tour.settled && eligible);
  useEffect(() => {
    if (visible) writePreference(guidedDemoStorageKey, 'offered');
  }, [visible]);
  if (!visible || !tour) return null;
  return (
    <aside
      aria-label="Guided demo invitation"
      className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-md border bg-parchment px-4 py-3 text-sm"
    >
      <p>New to OptiVoyage? Follow a buying decision through the workspace.</p>
      <div className="flex flex-wrap gap-2">
        <GuidedDemoButton />
        <Button variant="ghost" size="sm" onClick={tour.dismissOffer}>
          Skip tour
        </Button>
      </div>
    </aside>
  );
}
