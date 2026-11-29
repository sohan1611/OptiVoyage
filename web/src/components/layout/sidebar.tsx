import { Link } from '@tanstack/react-router';
import { PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { Logo } from '@/components/brand/Logo';
import { Button } from '@/components/ui/button';
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { navigation, settingsItem, type NavItem } from './navigation';
import { cn } from '@/lib/utils';
function NavLink({
  item,
  collapsed,
  onNavigate,
}: {
  item: NavItem;
  collapsed: boolean;
  onNavigate?: () => void;
}) {
  const Icon = item.icon;
  const link = (
    <Link
      to={'/app/' + item.slug}
      onClick={onNavigate}
      aria-label={item.title}
      activeOptions={{ exact: true, includeSearch: false }}
      className={cn(
        'group relative flex h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium text-subtle transition-colors hover:bg-secondary hover:text-foreground',
        collapsed && 'justify-center px-0',
      )}
      activeProps={{
        className: 'bg-coral-tint !text-primary dark:!text-coral',
        'aria-current': 'page',
      }}
    >
      <Icon className="size-[18px] shrink-0" aria-hidden="true" />
      {!collapsed && <span>{item.title}</span>}
    </Link>
  );
  return collapsed ? (
    <Tooltip>
      <TooltipTrigger asChild>{link}</TooltipTrigger>
      <TooltipContent side="right">{item.title}</TooltipContent>
    </Tooltip>
  ) : (
    link
  );
}
export function Sidebar({
  collapsed = false,
  onToggle,
  onNavigate,
  mobile = false,
}: {
  collapsed?: boolean;
  onToggle?: () => void;
  onNavigate?: () => void;
  mobile?: boolean;
}) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        className={cn(
          'flex h-22 shrink-0 items-center border-b px-6',
          collapsed && 'justify-center px-0',
          mobile && 'pr-12',
        )}
      >
        <Link to="/" aria-label="OptiVoyage home">
          <Logo markOnly={collapsed} size={collapsed ? 36 : 38} />
        </Link>
      </div>
      <nav
        aria-label="Main navigation"
        className={cn(
          'min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-6',
          collapsed && 'px-3',
        )}
      >
        {navigation.map((group) => (
          <section key={group.group} aria-label={group.group}>
            <h2 className={cn('eyebrow mb-2 px-3', collapsed && 'sr-only')}>
              {group.group}
            </h2>
            <div className="space-y-1">
              {group.items.map((item) => (
                <NavLink
                  key={item.slug}
                  item={item}
                  collapsed={collapsed}
                  onNavigate={onNavigate}
                />
              ))}
            </div>
          </section>
        ))}
      </nav>
      <div
        className={cn('shrink-0 space-y-3 border-t p-4', collapsed && 'px-3')}
      >
        <NavLink
          item={settingsItem}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
        {!mobile && (
          <Button
            variant="ghost"
            className={cn(
              'w-full justify-start text-xs',
              collapsed && 'justify-center px-0',
            )}
            onClick={onToggle}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
            {!collapsed && 'Collapse sidebar'}
          </Button>
        )}
        {!collapsed && (
          <div className="flex items-center justify-between px-3 pt-1 font-mono text-xs text-subtle">
            <span>TBO.COM</span>
            <span>VOYAGEHACK 4.0</span>
          </div>
        )}
      </div>
    </div>
  );
}
