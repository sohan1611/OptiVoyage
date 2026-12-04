import { BudgetDraftDialog } from '@/components/command-center/budget-draft-dialog';
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import { GuidedDemoOffer } from '@/components/guided-demo/guided-demo';
import { Outlet, useLocation } from '@tanstack/react-router';
import {
  AssistantInventoryContext,
  type AssistantInventory,
} from '@/components/assistant/inventory-context';
import { Sidebar } from './sidebar';
import { Topbar } from './topbar';
import { readPreference, writePreference } from '@/lib/storage';
import { allNavItems } from './navigation';
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetDescription,
} from '@/components/ui/sheet';

const sidebarKey = 'optivoyage-sidebar';

export default function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(
    () => readPreference(sidebarKey) === 'collapsed',
  );
  const toggleSidebar = () => {
    setCollapsed(!collapsed);
    writePreference(sidebarKey, collapsed ? 'expanded' : 'collapsed');
  };
  const pathname = useLocation({ select: (location) => location.pathname });
  const hash = useLocation({ select: (location) => location.hash });
  const header = useRef<HTMLElement>(null);
  const main = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const bar = header.current!;
    const scrollRoot = document.documentElement;
    const update = () =>
      scrollRoot.style.setProperty('--top-bar-height', bar.offsetHeight + 'px');
    update();
    const resize = new ResizeObserver(update);
    resize.observe(bar);
    return () => {
      resize.disconnect();
      scrollRoot.style.removeProperty('--top-bar-height');
    };
  }, []);
  useEffect(() => {
    if (!hash || !main.current) return;
    const scrollToTarget = () => {
      const target = document.getElementById(hash);
      if (!target) return false;
      target.scrollIntoView();
      return true;
    };
    if (scrollToTarget()) return;
    const observer = new MutationObserver(() => {
      if (scrollToTarget()) observer.disconnect();
    });
    observer.observe(main.current, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [pathname, hash]);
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
        <div className="app-shell flex min-h-dvh min-w-0">
          <aside className="sticky top-0 hidden h-dvh shrink-0 border-r lg:block">
            <Sidebar collapsed={collapsed} onCollapse={toggleSidebar} />
          </aside>
          <div className="app-content flex min-w-0 flex-1 flex-col">
            <Topbar headerRef={header} />
            <main
              id="main-content"
              ref={main}
              onFocus={(event) => {
                const bar = header.current;
                if (
                  bar &&
                  event.target.getBoundingClientRect().top <
                    bar.getBoundingClientRect().bottom
                )
                  event.target.scrollIntoView({ block: 'nearest' });
              }}
              tabIndex={-1}
              className="mx-auto w-full max-w-[1600px] min-w-0 flex-1 px-4 py-8 outline-none sm:px-8"
            >
              <BudgetDraftDialog />
              <GuidedDemoOffer />
              <Outlet />
            </main>
            <footer className="border-t">
              <div className="mx-auto flex w-full max-w-[1600px] flex-wrap items-center justify-between gap-2 px-4 py-6 text-sm text-subtle sm:px-8">
                <span>© 2026 OptiVoyage. All rights reserved.</span>
                <span>
                  {page?.title ?? 'Console'}
                  <span aria-hidden="true"> • </span>
                  Inventory intelligence for TBO.com
                </span>
              </div>
            </footer>
          </div>
        </div>
        <SheetContent side="left" className="border-y-0 border-l-0 bg-sidebar">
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
