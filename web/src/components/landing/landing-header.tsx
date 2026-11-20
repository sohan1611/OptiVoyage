import { useEffect, useState } from 'react';
import { Link } from '@tanstack/react-router';
import { Logo } from '@/components/brand/Logo';
import { ThemeToggle } from '@/components/layout/theme-toggle';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

const links = [
  ['How it works', 'how-it-works'],
  ['Decisions', 'decisions'],
  ['Proof', 'proof'],
  ['Team', 'team'],
] as const;

export function LandingHeader() {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  return (
    <header
      className={cn(
        'sticky top-0 z-40 border-b border-transparent',
        scrolled &&
          'border-border bg-background/95 shadow-soft backdrop-blur-md',
      )}
    >
      <a
        href="#main-content"
        className="sr-only rounded-lg bg-card px-4 py-3 focus:not-sr-only focus:absolute focus:top-2 focus:left-6 focus:z-50"
      >
        Skip to content
      </a>
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-3 gap-y-3 px-6 py-4 sm:px-10">
        <Link to="/" aria-label="OptiVoyage home">
          <Logo size={30} className="gap-1.5 [&>span]:text-lg" />
        </Link>
        <nav
          aria-label="Landing navigation"
          className="order-3 flex w-full justify-between gap-3 border-t pt-3 md:order-none md:w-auto md:gap-6 md:border-0 md:pt-0"
        >
          {links.map(([label, id]) => (
            <a
              key={id}
              href={`#${id}`}
              className="rounded-sm text-sm text-subtle underline-offset-4 hover:text-foreground hover:underline"
            >
              {label}
            </a>
          ))}
        </nav>
        <div className="flex items-center gap-1 sm:gap-3">
          <ThemeToggle />
          <Button
            asChild
            variant="coral"
            size="sm"
            className="px-2 text-xs sm:px-3 sm:text-sm"
          >
            <Link to="/app/command-center">Open the console</Link>
          </Button>
        </div>
      </div>
    </header>
  );
}
