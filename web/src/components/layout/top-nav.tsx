import { Link, useRouterState } from '@tanstack/react-router';
import { ChevronDown } from 'lucide-react';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { cn } from '@/lib/utils';
import { allNavItems, navigation, primaryNavSlugs } from './navigation';

const pill =
  'inline-flex h-10 items-center gap-1 rounded-full px-3 text-[13px] font-medium 2xl:px-4 whitespace-nowrap text-ink-2 transition-colors hover:bg-card hover:text-foreground';
const active = 'bg-primary !text-primary-foreground font-semibold shadow-soft';

/** Desktop pill navigation: the main pages, plus the rest grouped by lifecycle. */
export function TopNav() {
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const primary = primaryNavSlugs.flatMap(
    (slug) => allNavItems.find((item) => item.slug === slug) ?? [],
  );
  const more = navigation
    .map((group) => ({
      group: group.group,
      items: group.items.filter((item) => !primaryNavSlugs.includes(item.slug)),
    }))
    .filter((group) => group.items.length > 0);
  const moreActive = more.some((group) =>
    group.items.some((item) => pathname === '/app/' + item.slug),
  );
  return (
    <nav
      aria-label="Main navigation"
      className="hidden min-w-0 items-center gap-0.5 rounded-full bg-canvas-strip p-1 xl:flex"
    >
      {primary.map((item) => (
        <Link
          key={item.slug}
          to={'/app/' + item.slug}
          aria-label={item.title}
          activeOptions={{ exact: true, includeSearch: false }}
          className={pill}
          activeProps={{ className: active, 'aria-current': 'page' }}
        >
          {item.title}
        </Link>
      ))}
      <DropdownMenu>
        <DropdownMenuTrigger
          className={cn(pill, moreActive && active)}
          aria-label="More pages"
        >
          More <ChevronDown className="size-4" aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-52">
          {more.map((group) => (
            <div key={group.group} role="group" aria-label={group.group}>
              <DropdownMenuLabel className="eyebrow pt-2">
                {group.group}
              </DropdownMenuLabel>
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <DropdownMenuItem key={item.slug} asChild>
                    <Link
                      to={'/app/' + item.slug}
                      aria-current={
                        pathname === '/app/' + item.slug ? 'page' : undefined
                      }
                    >
                      <Icon className="size-4" aria-hidden="true" />
                      {item.title}
                    </Link>
                  </DropdownMenuItem>
                );
              })}
            </div>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </nav>
  );
}
