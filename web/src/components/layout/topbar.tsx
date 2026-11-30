import { Link, useRouterState } from '@tanstack/react-router';
import { Menu } from 'lucide-react';
import { Amount } from '@/components/ui/amount';
import { Assistant } from '@/components/assistant/assistant';
import { Logo } from '@/components/brand/Logo';
import { HelpDialog } from '@/components/settings/help-dialog';
import { Button } from '@/components/ui/button';
import { SheetTrigger } from '@/components/ui/sheet';
import { useMeta } from '@/api/hooks';
import { useSelectedPlan } from '@/api/planning-store';
import { usePlanningPreferences } from '@/lib/planning-preferences';
import { AccountMenu } from './account-menu';
import { DatasetBadge } from './dataset-badge';
import { allNavItems } from './navigation';
import { PageSwitcher } from './page-switcher';
import { TopNav } from './top-nav';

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
    <header className="sticky top-0 z-40 border-b bg-card/95 backdrop-blur supports-[backdrop-filter]:bg-card/85">
      <div className="mx-auto flex min-h-[72px] w-full max-w-[1600px] flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3 sm:px-7 xl:px-8 2xl:px-12">
        <SheetTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            className="xl:hidden"
            aria-label="Open navigation"
          >
            <Menu />
          </Button>
        </SheetTrigger>
        <Link
          to="/"
          aria-label="OptiVoyage home"
          className="shrink-0 rounded-full"
        >
          <Logo size={34} />
        </Link>
        <TopNav />
        <nav aria-label="Breadcrumb" className="sr-only">
          <ol>
            {page && <li>{page.group} ›</li>}
            <li aria-current="page">{page?.title ?? 'Console'}</li>
          </ol>
        </nav>
        <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-2">
          <DatasetBadge meta={meta} />
          {budget !== undefined && (
            <span className="rounded-full bg-peach px-3.5 py-2 text-xs font-semibold text-ink tabular-nums">
              Budget{' '}
              <Amount
                value={budget}
                options={{ compact: number_display === 'compact' }}
              />
            </span>
          )}
          <PageSwitcher triggerClassName="xl:hidden 2xl:inline-flex" />
          <HelpDialog compact triggerClassName="xl:hidden 2xl:inline-flex" />
          <Assistant pageTitle={page?.title ?? 'Console'} />
          <AccountMenu />
        </div>
      </div>
    </header>
  );
}
