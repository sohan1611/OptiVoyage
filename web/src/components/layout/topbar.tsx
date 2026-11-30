import { Amount } from '@/components/ui/amount';
import { Assistant } from '@/components/assistant/assistant';
import { DatasetBadge } from './dataset-badge';
import { useMeta } from '@/api/hooks';
import { useSelectedPlan } from '@/api/planning-store';
import { useRouterState } from '@tanstack/react-router';
import { PageSwitcher } from './page-switcher';
import { HelpDialog } from '@/components/settings/help-dialog';
import { Menu } from 'lucide-react';
import { allNavItems } from './navigation';
import { ThemeToggle } from './theme-toggle';
import { Button } from '@/components/ui/button';
import { SheetTrigger } from '@/components/ui/sheet';
import { usePlanningPreferences } from '@/lib/planning-preferences';
export function Topbar() {
  const { data: meta } = useMeta();
  const selected = useSelectedPlan();
  const { number_display } = usePlanningPreferences();
  const budget = selected.id ? selected.query.data?.request.budget : undefined;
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
        <nav aria-label="Breadcrumb" className="min-w-0 text-sm">
          <ol className="flex flex-wrap items-baseline gap-x-1.5">
            {page && (
              <li className="text-subtle">
                {page.group} <span aria-hidden="true">›</span>
              </li>
            )}
            <li aria-current="page" className="font-semibold">
              {page?.title ?? 'Console'}
            </li>
          </ol>
        </nav>
      </div>
      <div className="flex max-w-full flex-wrap items-center gap-2">
        <DatasetBadge meta={meta} />
        {budget !== undefined && (
          <span className="rounded-full border bg-card px-3 py-2 text-xs font-medium tabular-nums">
            Budget{' '}
            <span className="ml-1">
              {
                <Amount
                  value={budget}
                  options={{ compact: number_display === 'compact' }}
                />
              }
            </span>
          </span>
        )}
        <PageSwitcher />
        <HelpDialog compact />
        <Assistant pageTitle={page?.title ?? 'Console'} />
        <ThemeToggle />
      </div>
    </header>
  );
}
