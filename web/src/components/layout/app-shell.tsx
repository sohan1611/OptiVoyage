import { useCallback, useEffect, useState } from 'react';
import { Outlet, useLocation } from '@tanstack/react-router';
import {
  AssistantInventoryContext,
  type AssistantInventory,
} from '@/components/assistant/inventory-context';
import { Sidebar } from './sidebar';
import { Topbar } from './topbar';
import { allNavItems } from './navigation';
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetDescription,
} from '@/components/ui/sheet';

export default function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const pathname = useLocation({ select: (location) => location.pathname });
  const page = allNavItems.find((item) => pathname === '/app/' + item.slug);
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
    const media = window.matchMedia('(min-width: 1280px)');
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
        <div className="flex min-h-dvh w-full min-w-0 flex-col">
          <Topbar />
          <main
            id="main-content"
            tabIndex={-1}
            className="mx-auto w-full max-w-[1600px] min-w-0 flex-1 px-4 py-8 outline-none sm:px-7 sm:py-10 xl:px-12"
          >
            <Outlet />
          </main>
          <footer className="bg-canvas-strip">
            <div className="mx-auto flex w-full max-w-[1600px] flex-wrap items-center justify-between gap-2 px-4 py-6 text-sm text-subtle sm:px-7 xl:px-12">
              <span>© 2026 OptiVoyage. All rights reserved.</span>
              <span>
                {page?.title ?? 'Console'}
                <span aria-hidden="true"> • </span>
                Inventory intelligence for TBO.com
              </span>
            </div>
          </footer>
        </div>
        <SheetContent side="left">
          <SheetTitle className="sr-only">Console navigation</SheetTitle>
          <SheetDescription className="sr-only">
            Explore the OptiVoyage planning, demand and control workspaces.
          </SheetDescription>
          <Sidebar onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>
    </AssistantInventoryContext.Provider>
  );
}
