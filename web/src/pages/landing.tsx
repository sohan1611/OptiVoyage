import { GlossaryLabel } from '@/components/ui/glossary';
import { PageMetadata } from '@/components/layout/page-metadata';
import { Link } from '@tanstack/react-router';
import { motion, useReducedMotion } from 'motion/react';
import { PackageOpen, TicketX } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { LandingHeader } from '@/components/landing/landing-header';
import { Recommendation } from '@/components/landing/recommendation';
import { Pipeline } from '@/components/landing/pipeline';
import {
  decisions,
  proofMetrics,
  stack,
  team,
} from '@/components/landing/content';

const sectionClass = 'mx-auto w-full max-w-7xl px-6 py-16 sm:px-10 lg:py-24';
const headingClass = 'display text-4xl sm:text-5xl lg:text-6xl';

export default function Landing() {
  const reducedMotion = useReducedMotion();
  const entrance = reducedMotion ? false : { opacity: 0, y: 16 };

  return (
    <div className="min-h-dvh bg-background">
      <PageMetadata
        title="Inventory decisions, with conviction"
        description="Plan hotel and flight inventory purchases by weighing expected profit against downside risk within your budget."
      />
      <LandingHeader />
      <main id="main-content">
        <section aria-labelledby="hero-heading" className="hero-paper border-b">
          <div
            className={`${sectionClass} grid items-center gap-10 pt-12 lg:grid-cols-[1.1fr_1fr] lg:gap-8 lg:pt-20`}
          >
            <motion.div
              initial={entrance}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: reducedMotion ? 0 : 0.55 }}
            >
              <p className="eyebrow mb-7 max-w-md">
                TBO.COM VOYAGEHACK 4.0 · TEAM CODESAGEX
              </p>
              <div className="mb-6 h-1 w-12 bg-coral" aria-hidden="true" />
              <h1
                id="hero-heading"
                className="display text-[clamp(3.25rem,5.8vw,6.25rem)]"
              >
                Right inventory.
                <br />
                Right time.
                <br />
                <span className="text-primary">Right budget.</span>
              </h1>
              <p className="mt-7 max-w-xl text-base leading-relaxed text-subtle sm:text-lg">
                OptiVoyage recommends what to pre-buy, when, how much and at
                what price. It balances expected profit and downside risk within
                a fixed budget, using a simulated market.
              </p>
              <div className="mt-8 flex flex-wrap gap-3">
                <ConsoleButton />
                <Button asChild variant="outline" size="lg">
                  <a href="#how-it-works">See how it decides</a>
                </Button>
              </div>
              <p className="mt-8 border-t pt-5 font-mono text-xs leading-relaxed tracking-wider text-subtle uppercase">
                Hotels + flights · Fixed capital ·{' '}
                <GlossaryLabel label="Risk-adjusted profit" />
              </p>
            </motion.div>
            <motion.div
              className="min-w-0"
              initial={entrance}
              animate={{ opacity: 1, y: 0 }}
              transition={{
                duration: reducedMotion ? 0 : 0.65,
                delay: reducedMotion ? 0 : 0.12,
              }}
            >
              <Recommendation />
            </motion.div>
          </div>
        </section>

        <section aria-labelledby="problem-heading" className={sectionClass}>
          <p className="eyebrow mb-4">The inventory dilemma</p>
          <h2 id="problem-heading" className={headingClass}>
            Rooms and seats are perishable.
          </h2>
          <div className="mt-9 grid gap-4 md:grid-cols-2">
            <Card className="flex items-start gap-5 border-info/20 bg-info-tint p-6 sm:p-8">
              <TicketX
                className="mt-1 size-7 shrink-0 text-info"
                aria-hidden="true"
              />
              <div>
                <h3 className="text-xl font-semibold">Buy too little</h3>
                <p className="mt-2 leading-relaxed text-secondary-foreground">
                  → lose bookings to sell-outs
                </p>
              </div>
            </Card>
            <Card className="flex items-start gap-5 border-primary/20 bg-coral-tint p-6 sm:p-8">
              <PackageOpen
                className="mt-1 size-7 shrink-0 text-primary"
                aria-hidden="true"
              />
              <div>
                <h3 className="text-xl font-semibold">Buy too much</h3>
                <p className="mt-2 leading-relaxed text-secondary-foreground">
                  → unsold stock burns margin
                </p>
              </div>
            </Card>
          </div>
          <p className="mt-7 max-w-3xl text-lg leading-relaxed text-subtle">
            With a fixed budget, weigh potential returns against the cost of
            unsold rooms and seats.
          </p>
        </section>

        <section
          id="decisions"
          aria-labelledby="decisions-heading"
          className="scroll-mt-40 border-y bg-secondary/50 md:scroll-mt-24"
        >
          <div className={sectionClass}>
            <p className="eyebrow mb-4">From uncertainty to a buy list</p>
            <h2 id="decisions-heading" className={headingClass}>
              Five decisions. One plan.
            </h2>
            <ol className="mt-10 grid gap-4 md:grid-cols-6 xl:grid-cols-5">
              {decisions.map(({ title, answer }, index) => (
                <li
                  key={title}
                  className="min-w-0 md:col-span-2 md:last:col-span-3 xl:col-span-1 xl:last:col-span-1"
                >
                  <Card className="h-full p-6">
                    <span
                      className="font-mono text-sm text-info"
                      aria-hidden="true"
                    >
                      0{index + 1}
                    </span>
                    <h3 className="mt-6 text-xl leading-snug font-semibold">
                      {title}
                    </h3>
                    <p className="mt-4 leading-relaxed text-subtle">
                      OptiVoyage answers with {answer}.
                    </p>
                  </Card>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section
          id="how-it-works"
          aria-labelledby="how-heading"
          className={`${sectionClass} scroll-mt-40 md:scroll-mt-24`}
        >
          <p className="eyebrow mb-4">How it works</p>
          <h2 id="how-heading" className={headingClass}>
            Signals in. Decisions out.
          </h2>
          <Pipeline />
        </section>

        <section
          id="proof"
          aria-labelledby="proof-heading"
          className="scroll-mt-40 border-y bg-card md:scroll-mt-24"
        >
          <div className={sectionClass}>
            <div className="flex flex-wrap items-center gap-4">
              <p className="eyebrow">Proof, with a fair comparison</p>
              <Badge variant="info">Evaluation framework</Badge>
            </div>
            <h2 id="proof-heading" className={`${headingClass} mt-5 max-w-3xl`}>
              Measured against the alternatives.
            </h2>
            <p className="mt-6 max-w-3xl text-lg leading-relaxed text-subtle">
              A simulated market with known ground truth. Rolling backtests at
              equal budget against “buy last year's volume”, a proportional
              rule, a risk-neutral newsvendor and a perfect-foresight oracle.
            </p>
            <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {proofMetrics.map(({ id, label, value }) => (
                <Card key={id} className="bg-background p-6">
                  <h3 className="min-h-12 text-base font-semibold">
                    <GlossaryLabel label={label} />
                  </h3>
                  <p
                    className="mt-6 border-t pt-5 text-sm leading-relaxed text-subtle"
                    data-proof-value
                  >
                    {value}
                  </p>
                </Card>
              ))}
            </div>
          </div>
        </section>

        <section
          aria-labelledby="scale-heading"
          className={`${sectionClass} border-b`}
        >
          <div className="grid gap-8 lg:grid-cols-[0.75fr_1.25fr] lg:gap-16">
            <div>
              <p className="eyebrow mb-4">A core that travels</p>
              <h2 id="scale-heading" className={headingClass}>
                Built for TBO scale.
              </h2>
            </div>
            <div>
              <ul
                aria-label="Technology stack"
                className="flex flex-wrap gap-2"
              >
                {stack.map((technology) => (
                  <li key={technology}>
                    <Badge
                      variant="outline"
                      className="bg-card px-3 py-2 font-mono text-sm text-foreground"
                    >
                      {technology}
                    </Badge>
                  </li>
                ))}
              </ul>
              <p className="mt-6 text-lg leading-relaxed text-subtle">
                Engine-first architecture: the same optimization core runs the
                console today and TBO's daily planning tomorrow.
              </p>
            </div>
          </div>
        </section>

        <section
          id="team"
          aria-labelledby="team-heading"
          className={`${sectionClass} scroll-mt-40 md:scroll-mt-24`}
        >
          <p className="eyebrow mb-4">Team CodeSageX</p>
          <h2 id="team-heading" className={headingClass}>
            The people behind the plan.
          </h2>
          <ul className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {team.map(({ name, initials }) => (
              <li key={name}>
                <Card className="h-full p-6">
                  <span
                    className="inline-flex size-12 items-center justify-center rounded-full border border-info/20 bg-info-tint font-mono text-sm text-info"
                    aria-hidden="true"
                  >
                    {initials}
                  </span>
                  <h3 className="mt-6 text-lg font-semibold">{name}</h3>
                </Card>
              </li>
            ))}
          </ul>
        </section>

        <section
          aria-labelledby="cta-heading"
          className="hero-paper border-y bg-secondary/50"
        >
          <div
            className={`${sectionClass} flex flex-col items-start justify-between gap-8 sm:flex-row sm:items-center`}
          >
            <div>
              <p className="eyebrow mb-4">Put the next rupee to work</p>
              <h2 id="cta-heading" className={headingClass}>
                Ready to see the plan?
              </h2>
            </div>
            <ConsoleButton />
          </div>
        </section>
      </main>
      <footer className="mx-auto flex w-full max-w-7xl flex-wrap justify-between gap-3 px-6 py-7 text-xs leading-relaxed text-subtle sm:px-10">
        <span>TBO.com VoyageHack 4.0 · Team CodeSageX · Prototype build</span>
        <span>{new Date().getFullYear()}</span>
      </footer>
    </div>
  );
}

function ConsoleButton() {
  return (
    <Button asChild variant="coral" size="lg">
      <Link to="/app/command-center">Open the console</Link>
    </Button>
  );
}
