import type { Ref } from 'react';
import { useRouterState } from '@tanstack/react-router';
import { Menu } from 'lucide-react';
import { Amount } from '@/components/ui/amount';
import { Assistant } from '@/components/assistant/assistant';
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

export function Topbar({ headerRef }: { headerRef: Ref<HTMLElement> }) {
  const { data: meta } = useMeta();
  const selected = useSelectedPlan();
  const { number_display } = usePlanningPreferences();
  const budget =
    selected.id && !selected.missing
      ? selected.query.data?.request.budget
      : undefined;
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const page = allNavItems.find((item) => pathname === '/app/' + item.slug);
  return (
    <header
      ref={headerRef}
      className="sticky top-0 z-40 border-b bg-background"
    >
      <div className="mx-auto flex min-h-16 w-full max-w-[1600px] flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2 sm:px-8">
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
        <nav aria-label="Breadcrumb">
          <ol className="flex flex-wrap items-center gap-x-2 text-sm">
            <li className="text-subtle">Workspace</li>
            <li aria-hidden="true" className="text-subtle">
              /
            </li>
            <li aria-current="page" className="font-medium">
              {page?.title ?? 'Console'}
            </li>
          </ol>
        </nav>
        <div className="flex max-w-full flex-wrap items-center gap-2 lg:ml-auto">
          {budget !== undefined && (
            <span className="hidden text-xs font-medium text-subtle xl:inline">
              Budget{' '}
              <Amount
                value={budget}
                options={{ compact: number_display === 'compact' }}
              />
            </span>
          )}
          <DatasetBadge meta={meta} />
          <Assistant pageTitle={page?.title ?? 'Console'} />
          <AccountMenu />
        </div>
        <PageSwitcher triggerClassName="hidden" />
        <HelpDialog compact triggerClassName="hidden" />
      </div>
    </header>
  );
}
