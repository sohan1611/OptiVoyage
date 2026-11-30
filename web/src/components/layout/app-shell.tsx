import { useCallback, useEffect, useState } from 'react';
import { Outlet, useLocation } from '@tanstack/react-router';
import {
  AssistantInventoryContext,
  type AssistantInventory,
} from '@/components/assistant/inventory-context';
import { Sidebar } from './sidebar';
import { Topbar } from './topbar';
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetDescription,
} from '@/components/ui/sheet';
import { readPreference, writePreference } from '@/lib/storage';
import { cn } from '@/lib/utils';
export default function AppShell() {
  const [collapsed, setCollapsed] = useState(
    () => readPreference('optivoyage-sidebar') === 'collapsed',
  );
  const [mobileOpen, setMobileOpen] = useState(false);
  const pathname = useLocation({ select: (location) => location.pathname });
  const [view, setView] = useState<AssistantInventory>();
  const publish = useCallback(
    (inventory: Omit<AssistantInventory, 'pathname'>) => {
      const current = { ...inventory, pathname };
      setView(current);
      return () =>
        setView((previous) => (previous === current ? undefined : previous));
    },
    [pathname],
  );
  useEffect(() => {
    writePreference('optivoyage-sidebar', collapsed ? 'collapsed' : 'expanded');
  }, [collapsed]);
  useEffect(() => {
    const media = window.matchMedia('(min-width: 1024px)');
    const close = (event: MediaQueryListEvent) => {
      if (event.matches) setMobileOpen(false);
    };
    media.addEventListener('change', close);
    return () => media.removeEventListener('change', close);
  }, []);
  return (
    <AssistantInventoryContext.Provider value={{ view, publish }}>
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <a
          href="#main-content"
          className="fixed top-3 left-3 z-[100] -translate-y-24 rounded-lg bg-ink px-4 py-3 text-paper focus:translate-y-0"
        >
          Skip to content
        </a>
        <div className="flex min-h-dvh w-full">
          <aside
            aria-label="Desktop sidebar"
            className={cn(
              'sticky top-0 hidden h-dvh shrink-0 border-r bg-card lg:block',
              collapsed ? 'w-20' : 'w-64',
            )}
          >
            <Sidebar
              collapsed={collapsed}
              onToggle={() => setCollapsed((value) => !value)}
            />
          </aside>
          <div className="flex min-w-0 flex-1 flex-col">
            <Topbar />
            <main
              id="main-content"
              tabIndex={-1}
              className="mx-auto w-full max-w-[1600px] min-w-0 flex-1 px-4 py-8 outline-none sm:px-7 sm:py-10 xl:px-9"
            >
              <Outlet />
            </main>
            <footer className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-4 text-xs text-subtle sm:px-7 xl:px-9">
              <span>OptiVoyage / TBO.com</span>
              <span className="font-mono">DECISIONS, WITH CONVICTION.</span>
            </footer>
          </div>
        </div>
        <SheetContent side="left">
          <SheetTitle className="sr-only">Console navigation</SheetTitle>
          <SheetDescription className="sr-only">
            Explore the OptiVoyage planning, demand and control workspaces.
          </SheetDescription>
          <Sidebar mobile onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>
    </AssistantInventoryContext.Provider>
  );
}
