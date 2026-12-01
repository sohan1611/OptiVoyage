import { useEffect, useRef, useState } from 'react';
import { Link } from '@tanstack/react-router';
import { useGuidedDemo } from '@/components/guided-demo/context';
import { CircleHelp } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import { allNavItems } from '@/components/layout/navigation';
import { glossary } from '@/lib/glossary';
import { simulationDescription } from '@/lib/provenance';
import { resetDemoData } from '@/lib/reset-demo';

type Screen = (typeof allNavItems)[number]['slug'];
const workflow: { screens: Screen[]; instruction: string }[] = [
  {
    screens: ['opportunities', 'suppliers'],
    instruction:
      'Discover inventory with strong margins and demand, then compare suppliers.',
  },
  {
    screens: ['demand', 'model-lab'],
    instruction:
      'Check the forecast range and how well the model has performed.',
  },
  {
    screens: ['optimizer'],
    instruction:
      'Set a maximum budget and run a plan with your risk and concentration limits.',
  },
  {
    screens: ['compare'],
    instruction:
      'Compare settings, expected results and the lines each plan buys.',
  },
  {
    screens: ['pricing', 'risk'],
    instruction:
      'Review buy deadlines, pricing and what could happen under weaker demand.',
  },
  {
    screens: ['calendar', 'financials', 'orders'],
    instruction:
      'Review purchase deadlines, cash flows and procurement orders.',
  },
  {
    screens: ['live-ops'],
    instruction: 'Advance a simulated session and review its inventory alerts.',
  },
  {
    screens: ['proof'],
    instruction:
      'Compare seasonal results with the baseline strategies and hindsight benchmark.',
  },
];

function ScreenLink({ slug }: { slug: Screen }) {
  return (
    <DialogClose asChild>
      <Link
        to={'/app/' + slug}
        className="text-info underline underline-offset-4"
      >
        {allNavItems.find((page) => page.slug === slug)?.title}
      </Link>
    </DialogClose>
  );
}

export const openHelpEvent = 'optivoyage:open-help';

export function HelpDialog({
  compact = false,
  triggerClassName,
}: {
  compact?: boolean;
  triggerClassName?: string;
}) {
  const tour = useGuidedDemo();
  const restartTour = useRef(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const [status, setStatus] = useState('');
  const [open, setOpen] = useState(false);
  const opener = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!compact) return;
    const show = (event: Event) => {
      if (event instanceof CustomEvent && event.detail instanceof HTMLElement) {
        opener.current = event.detail;
      }
      setOpen(true);
    };
    window.addEventListener(openHelpEvent, show);
    return () => window.removeEventListener(openHelpEvent, show);
  }, [compact]);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {compact ? (
          <Button
            ref={trigger}
            variant="ghost"
            size="icon"
            className={triggerClassName}
            aria-label="Help & methodology"
            title="Help & methodology"
          >
            <CircleHelp aria-hidden="true" />
          </Button>
        ) : (
          <Button ref={trigger} variant="outline">
            Help &amp; methodology
          </Button>
        )}
      </DialogTrigger>
      <DialogContent
        className="max-w-2xl"
        onCloseAutoFocus={(event) => {
          if (restartTour.current && tour) {
            event.preventDefault();
            restartTour.current = false;
            tour.start(opener.current ?? trigger.current);
            opener.current = null;
            return;
          }
          if (!opener.current) return;
          event.preventDefault();
          opener.current.focus();
          opener.current = null;
        }}
      >
        <DialogTitle className="pr-6">Help &amp; methodology</DialogTitle>
        <DialogDescription>{simulationDescription}</DialogDescription>
        {tour && (
          <div>
            <Button
              variant="outline"
              onClick={() => {
                restartTour.current = true;
                setOpen(false);
              }}
            >
              Restart guided demo
            </Button>
          </div>
        )}
        <section aria-labelledby="help-workflow" className="border-t pt-4">
          <h3 id="help-workflow" className="mb-2 font-semibold">
            Decision workflow
          </h3>
          <p className="mb-2 text-sm">
            Start in <ScreenLink slug="command-center" /> for the current plan.
            Edit your defaults in <ScreenLink slug="settings" />.
          </p>
          <ol className="list-decimal space-y-2 pl-5 text-sm">
            {workflow.map(({ screens, instruction }) => (
              <li key={screens[0]}>
                {instruction}{' '}
                {screens.map((slug, index) => (
                  <span key={slug}>
                    {index > 0 && ' · '}
                    <ScreenLink slug={slug} />
                  </span>
                ))}
              </li>
            ))}
          </ol>
        </section>
        <section aria-labelledby="help-glossary" className="border-t pt-4">
          <h3 id="help-glossary" className="mb-2 font-semibold">
            Glossary
          </h3>
          <dl className="grid gap-3 text-sm sm:grid-cols-2 [&>div]:border-b [&>div]:pb-2">
            {glossary.map(([term, , definition]) => (
              <div key={term}>
                <dt className="font-medium">{term}</dt>
                <dd className="text-subtle">{definition}</dd>
              </div>
            ))}
          </dl>
        </section>
        <div className="space-y-2 border-t pt-3">
          <Dialog>
            <DialogTrigger asChild>
              <Button variant="outline" className="h-auto whitespace-normal">
                Reset this browser’s demo data
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogTitle className="pr-6">
                Reset this browser’s demo data?
              </DialogTitle>
              <DialogDescription>
                The reset clears these local records.
              </DialogDescription>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                <li>Planning preferences</li>
                <li>Recent plan IDs and labels</li>
                <li>Assistant conversation in this tab</li>
                <li>Alert snoozes in this tab</li>
              </ul>
              <DialogFooter>
                <DialogClose asChild>
                  <Button variant="outline">Cancel</Button>
                </DialogClose>
                <DialogClose asChild>
                  <Button
                    variant="coral"
                    onClick={() =>
                      setStatus(
                        resetDemoData()
                          ? 'Browser demo data reset.'
                          : 'Demo data reset for this visit. Browser storage could not be cleared.',
                      )
                    }
                  >
                    Reset demo data
                  </Button>
                </DialogClose>
              </DialogFooter>
            </DialogContent>
          </Dialog>
          {status && (
            <p role="status" className="text-sm text-subtle">
              {status}
            </p>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
