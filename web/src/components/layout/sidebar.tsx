import { Link } from '@tanstack/react-router';
import { PanelLeftClose, PanelLeftOpen, Search } from 'lucide-react';
import { Logo } from '@/components/brand/Logo';
import { useCanManageUsers, useMe } from '@/api/identity-hooks';
import { useAccountsCapability } from '@/api/capabilities';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { openAccountEvent } from './account-menu';
import { navigation } from './navigation';
import { openSwitcherEvent } from './page-switcher';

export function Sidebar({
  collapsed = false,
  onCollapse,
  onNavigate,
}: {
  collapsed?: boolean;
  onCollapse?: () => void;
  onNavigate?: () => void;
}) {
  const canManageUsers = useCanManageUsers();
  const { data: me } = useMe();
  const accounts = useAccountsCapability();
  const signedIn = me?.auth_mode === 'accounts' && me.signed_in;
  const workspace = signedIn ? me.tenant : 'Procurement workspace';
  const accountText = signedIn
    ? (me.email ?? 'Account / help')
    : accounts?.available
      ? accounts.signup_available
        ? 'Sign in or create an account'
        : 'Sign in'
      : 'Account / help';
  const accountLabel = workspace + ', Account / help';
  const open = (eventName: string) => {
    if (onNavigate) {
      onNavigate();
      requestAnimationFrame(() => window.dispatchEvent(new Event(eventName)));
    } else {
      window.dispatchEvent(new Event(eventName));
    }
  };
  return (
    <div
      className={cn(
        'flex h-full min-h-0 flex-col bg-sidebar',
        onCollapse && (collapsed ? 'w-16' : 'w-60'),
      )}
    >
      <div
        className={cn(
          'relative flex shrink-0 px-4 pt-5 pb-4',
          collapsed && 'flex-col items-center gap-2 px-2',
        )}
      >
        <Link
          to="/"
          aria-label="OptiVoyage home"
          onClick={onNavigate}
          className="inline-flex min-w-0 items-center gap-2"
        >
          <Logo markOnly size={32} />
          {!collapsed && (
            <span className="grid">
              <span className="leading-tight font-semibold">OptiVoyage</span>
              <span className="text-[11px] text-subtle">
                Inventory intelligence
              </span>
            </span>
          )}
        </Link>
        {onCollapse && (
          <Button
            variant="ghost"
            size="icon-sm"
            className={cn(!collapsed && 'absolute top-5 right-2')}
            onClick={onCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          </Button>
        )}
      </div>
      <div className={cn('px-4 pb-3', collapsed && 'px-2')}>
        <Button
          variant="outline"
          size="sm"
          aria-label="Search or jump to a page"
          aria-keyshortcuts="Control+K Meta+K"
          title="Search or jump to a page (Ctrl+K)"
          className={cn(
            'w-full gap-2 bg-transparent text-subtle',
            collapsed ? 'px-0' : 'justify-start px-2',
          )}
          onClick={() => open(openSwitcherEvent)}
        >
          <Search aria-hidden="true" />
          {!collapsed && (
            <>
              <span>Search / jump to…</span>
              <kbd className="ml-auto text-[11px]">Ctrl K</kbd>
            </>
          )}
        </Button>
      </div>
      <nav
        aria-label={onCollapse ? 'Main navigation' : 'All pages'}
        className={cn(
          'min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-1',
          collapsed && 'px-2',
        )}
      >
        {navigation.map((group) => (
          <section key={group.group} aria-label={group.group}>
            <h2
              className={cn('eyebrow px-2 text-[10px]', collapsed && 'sr-only')}
            >
              {group.group}
            </h2>
            {group.items
              .filter(({ slug }) => slug !== 'users' || canManageUsers)
              .map(({ slug, title, icon: Icon }) => (
                <Link
                  key={slug}
                  to={'/app/' + slug}
                  onClick={onNavigate}
                  aria-label={title}
                  title={collapsed ? title : undefined}
                  activeOptions={{ exact: true, includeSearch: false }}
                  className={cn(
                    'relative flex min-h-8 items-center gap-2 rounded-md border border-transparent px-2 text-sm text-subtle hover:bg-parchment hover:text-foreground focus-visible:outline-offset-0',
                    collapsed && 'justify-center px-0',
                  )}
                  activeProps={{
                    className:
                      'border-line bg-parchment !text-foreground font-semibold before:absolute before:inset-y-1 before:left-0 before:w-0.5 before:rounded-full before:bg-current',
                    'aria-current': 'page',
                  }}
                >
                  <Icon className="size-4 shrink-0" aria-hidden="true" />
                  {!collapsed && <span>{title}</span>}
                </Link>
              ))}
          </section>
        ))}
      </nav>
      <div className={cn('shrink-0 border-t p-3', collapsed && 'px-2')}>
        <button
          type="button"
          onClick={() => open(openAccountEvent)}
          aria-label={accountLabel}
          title={collapsed ? accountLabel : undefined}
          className={cn(
            'flex w-full items-center gap-2 rounded-md p-1 text-left hover:bg-parchment',
            collapsed && 'justify-center',
          )}
        >
          <span
            aria-hidden="true"
            className="grid size-8 shrink-0 place-items-center rounded-full bg-line text-xs font-semibold text-foreground"
          >
            {signedIn ? (me.email?.slice(0, 2).toUpperCase() ?? 'PW') : 'PW'}
          </span>
          {!collapsed && (
            <span className="grid min-w-0">
              <span className="text-sm font-medium wrap-anywhere">
                {workspace}
              </span>
              <span className="text-xs wrap-anywhere text-subtle">
                {accountText}
              </span>
            </span>
          )}
        </button>
      </div>
    </div>
  );
}
