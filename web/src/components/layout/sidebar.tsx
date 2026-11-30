import { Link } from '@tanstack/react-router';
import { Logo } from '@/components/brand/Logo';
import { navigation, type NavItem } from './navigation';

function NavLink({
  item,
  onNavigate,
}: {
  item: NavItem;
  onNavigate?: () => void;
}) {
  const Icon = item.icon;
  return (
    <Link
      to={'/app/' + item.slug}
      onClick={onNavigate}
      aria-label={item.title}
      activeOptions={{ exact: true, includeSearch: false }}
      className="group relative flex h-10 items-center gap-3 rounded-full px-4 text-sm font-medium text-subtle transition-colors hover:bg-secondary hover:text-foreground"
      activeProps={{
        className: 'bg-primary !text-primary-foreground font-semibold',
        'aria-current': 'page',
      }}
    >
      <Icon className="size-[18px] shrink-0" aria-hidden="true" />
      <span>{item.title}</span>
    </Link>
  );
}

/** Every page grouped by business lifecycle; used by the narrow-screen drawer. */
export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-[72px] shrink-0 items-center border-b px-6 pr-12">
        <Link to="/" aria-label="OptiVoyage home" onClick={onNavigate}>
          <Logo size={34} />
        </Link>
      </div>
      <nav
        aria-label="All pages"
        className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-6"
      >
        {navigation.map((group) => (
          <section key={group.group} aria-label={group.group}>
            <h2 className="eyebrow mb-2 px-4">{group.group}</h2>
            <div className="space-y-1">
              {group.items.map((item) => (
                <NavLink key={item.slug} item={item} onNavigate={onNavigate} />
              ))}
            </div>
          </section>
        ))}
      </nav>
    </div>
  );
}
