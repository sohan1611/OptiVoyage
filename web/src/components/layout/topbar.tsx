import { useRouterState } from '@tanstack/react-router';
import { Menu, Sparkles } from 'lucide-react';
import { allNavItems } from './navigation';
import { ThemeToggle } from './theme-toggle';
import { Button } from '@/components/ui/button';
import {
  Tooltip,
  TooltipTrigger,
  TooltipContent,
} from '@/components/ui/tooltip';
import { SheetTrigger } from '@/components/ui/sheet';
import { formatINR } from '@/lib/format';
export function Topbar() {
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const page = allNavItems.find((item) => pathname === '/app/' + item.slug);
  return (
    <header className="flex min-h-22 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b bg-background/95 px-4 py-4 sm:px-7 xl:px-9">
      <div className="flex min-w-0 items-center gap-2">
        <SheetTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            className="lg:hidden"
            aria-label="Open navigation"
          >
            <Menu />
          </Button>
        </SheetTrigger>
        <span className="truncate text-sm font-semibold">
          {page?.title ?? 'Console'}
        </span>
        <span className="mx-2 hidden h-4 border-l xl:block" />
        <span className="hidden font-mono text-xs text-subtle xl:block">
          Inventory intelligence
        </span>
      </div>
      <div className="flex max-w-full flex-wrap items-center gap-2">
        <span className="hidden rounded-full border bg-card px-3 py-2 text-xs text-subtle md:inline-flex">
          As of 20 Nov 2026
        </span>
        <span className="rounded-full border bg-card px-3 py-2 text-xs font-medium tabular-nums">
          Budget <span className="ml-1">{formatINR(50_000_000)}</span>
        </span>
        <ThemeToggle />
        <Tooltip>
          <TooltipTrigger asChild>
            <span
              role="button"
              aria-disabled="true"
              tabIndex={0}
              className="inline-flex rounded-lg focus-visible:ring-2 focus-visible:ring-ring"
              aria-label="Ask OptiVoyage: Arrives in the finale build"
            >
              <Button
                disabled
                aria-label="Ask OptiVoyage"
                variant="outline"
                size="sm"
                className="gap-1.5"
              >
                <Sparkles />
                <span className="hidden sm:inline">Ask OptiVoyage</span>
              </Button>
            </span>
          </TooltipTrigger>
          <TooltipContent>Arrives in the finale build</TooltipContent>
        </Tooltip>
      </div>
    </header>
  );
}
