import { useEffect, useId, useRef, type CSSProperties } from 'react';
import { X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { guidedSteps, type GuidedStep } from './steps';
import { useGuideAnchor } from './use-anchor';

export function GuidedStepPanel({
  step,
  number,
  routeReady,
  onBack,
  onNext,
  onDismiss,
}: {
  step: GuidedStep;
  number: number;
  routeReady: boolean;
  onBack: () => void;
  onNext: () => void;
  onDismiss: () => void;
}) {
  const panel = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  const position = useGuideAnchor(routeReady ? step.target : undefined, panel);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [number]);
  return (
    <section
      ref={panel}
      role="dialog"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      data-placement={position ? 'anchored' : 'center'}
      className={cn(
        'fixed z-[45] max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-[23rem] overflow-y-auto rounded-md border border-line-2 bg-card p-4 text-card-foreground shadow-float sm:p-5 print:hidden',
        position
          ? 'bottom-4 left-1/2 -translate-x-1/2 md:top-[var(--guided-demo-top)] md:bottom-auto md:left-[var(--guided-demo-left)] md:translate-x-0'
          : 'top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2',
      )}
      style={
        position
          ? ({
              '--guided-demo-left': position.left + 'px',
              '--guided-demo-top': position.top + 'px',
            } as CSSProperties)
          : undefined
      }
    >
      <div className="relative pr-9">
        <p className="eyebrow">Guided demo</p>
        <p className="mt-1 text-xs text-subtle">
          Step {number} of {guidedSteps.length}
        </p>
        <h2
          id={titleId}
          ref={heading}
          tabIndex={-1}
          aria-live="polite"
          className="mt-2 font-editorial text-2xl leading-tight"
        >
          {step.title}
        </h2>
        <Button
          size="icon-sm"
          variant="ghost"
          aria-label="Close guided demo"
          className="absolute top-0 right-0"
          onClick={onDismiss}
        >
          <X aria-hidden="true" />
        </Button>
      </div>
      <p
        id={descriptionId}
        className="mt-3 text-sm leading-relaxed text-subtle"
      >
        {step.description}
      </p>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t pt-3">
        <Button size="sm" variant="ghost" onClick={onDismiss}>
          Skip tour
        </Button>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={number === 1}
            onClick={onBack}
          >
            Back
          </Button>
          <Button size="sm" onClick={onNext}>
            {number === guidedSteps.length ? 'Finish tour' : 'Next'}
          </Button>
        </div>
      </div>
    </section>
  );
}
