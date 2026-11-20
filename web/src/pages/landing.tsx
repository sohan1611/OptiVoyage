import { Link } from '@tanstack/react-router';
import { Logo } from '@/components/brand/Logo';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/layout/theme-toggle';
export default function Landing() {
  return (
    <div className="hero-paper flex min-h-dvh flex-col">
      <header className="mx-auto flex w-full max-w-7xl items-center justify-between px-6 py-7 sm:px-10">
        <Link to="/" aria-label="OptiVoyage home">
          <Logo />
        </Link>
        <ThemeToggle />
      </header>
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col justify-center px-6 py-16 sm:px-10 lg:py-24">
        <p className="eyebrow mb-8 max-w-lg">
          TBO.COM VOYAGEHACK 4.0 · TEAM CODESAGEX
        </p>
        <div className="relative max-w-5xl">
          <div className="mb-6 h-1.5 w-16 rounded-full bg-coral" />
          <h1 className="display text-[clamp(3.4rem,7.8vw,7.5rem)]">
            Right inventory.
            <br />
            Right time.
            <br />
            <span className="text-info">Right budget.</span>
          </h1>
        </div>
        <p className="mt-8 max-w-xl text-lg leading-relaxed text-subtle">
          AI that tells TBO.com what to pre-buy, when, how much and at what
          price — within a fixed budget.
        </p>
        <div className="mt-10">
          <Button asChild variant="ink" size="lg">
            <Link to="/app/command-center">Open the console</Link>
          </Button>
        </div>
        <div className="mt-16 flex max-w-lg flex-wrap gap-x-8 gap-y-3 border-t pt-6 font-mono text-xs tracking-wider text-subtle uppercase">
          <span>Hotels + flights</span>
          <span>Fixed capital</span>
          <span>Risk-adjusted returns</span>
        </div>
      </main>
      <footer className="mx-auto flex w-full max-w-7xl flex-wrap justify-between gap-3 px-6 py-6 text-xs text-subtle sm:px-10">
        <span>Built for TBO.com leadership.</span>
        <span>OptiVoyage · Team CodeSageX</span>
      </footer>
    </div>
  );
}
