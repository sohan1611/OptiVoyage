import { useEffect, useState } from 'react';
import { Link } from '@tanstack/react-router';
import { Logo } from '@/components/brand/Logo';
import { ThemeToggle } from '@/components/layout/theme-toggle';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

const links = [
  ['Problem', 'problem'],
  ['Decisions', 'decisions'],
  ['How it works', 'how-it-works'],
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
        'sticky top-0 z-40 border-b bg-background',
        scrolled && 'bg-background/95 backdrop-blur-md',
      )}
    >
      <a
        href="#main-content"
        className="sr-only rounded-lg bg-card px-4 py-3 focus:not-sr-only focus:absolute focus:top-2 focus:left-6 focus:z-50"
      >
        Skip to content
      </a>
      <div className="mx-auto flex max-w-[96rem] flex-wrap items-center justify-between gap-x-2 gap-y-3 px-5 py-3 sm:px-8 lg:px-12">
        <Link to="/" aria-label="OptiVoyage home">
          <Logo size={30} className="gap-1.5 [&>span]:text-lg" />
        </Link>
        <nav
          aria-label="Landing navigation"
          className="order-3 flex w-full justify-between gap-2 border-t pt-2 md:order-none md:w-auto md:gap-5 md:border-0 md:pt-0"
        >
          {links.map(([label, id]) => (
            <a
              key={id}
              href={`#${id}`}
              className="rounded-sm text-xs text-subtle underline-offset-4 hover:text-foreground hover:underline sm:text-sm"
            >
              {label}
            </a>
          ))}
        </nav>
        <div className="flex items-center gap-1 sm:gap-3">
          <ThemeToggle />
          <Button asChild size="sm" className="px-2 text-xs sm:px-3 sm:text-sm">
            <Link to="/app/command-center">Open workspace</Link>
          </Button>
        </div>
      </div>
    </header>
  );
}
