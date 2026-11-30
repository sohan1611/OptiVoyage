import { Link } from '@tanstack/react-router';
import {
  Database,
  Monitor,
  Moon,
  Settings,
  Sun,
  UserRound,
} from 'lucide-react';
import { CircleHelp, Search } from 'lucide-react';
import { useTheme } from '@/app/theme-context';
import { openHelpEvent } from '@/components/settings/help-dialog';
import { openSwitcherEvent } from './page-switcher';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';

/** The round account control: workspace links and appearance. */
export function AccountMenu() {
  const { theme, setTheme } = useTheme();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label="Account and appearance"
        className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-coral-deep text-white shadow-soft transition hover:brightness-110"
      >
        <UserRound className="size-[18px]" aria-hidden="true" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-56">
        <DropdownMenuLabel>Demo workspace</DropdownMenuLabel>
        <DropdownMenuItem
          onSelect={() => window.dispatchEvent(new Event(openSwitcherEvent))}
        >
          <Search className="size-4" aria-hidden="true" />
          Switch page
          <span className="ml-auto text-xs text-subtle">Ctrl+K</span>
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={() => window.dispatchEvent(new Event(openHelpEvent))}
        >
          <CircleHelp className="size-4" aria-hidden="true" />
          Help &amp; methodology
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link to="/app/settings">
            <Settings className="size-4" aria-hidden="true" />
            Settings
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link to="/app/data-sources">
            <Database className="size-4" aria-hidden="true" />
            Data sources
          </Link>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>Appearance</DropdownMenuLabel>
        <DropdownMenuRadioGroup
          value={theme}
          onValueChange={(value) => {
            if (value === 'light' || value === 'dark' || value === 'system')
              setTheme(value);
          }}
        >
          <DropdownMenuRadioItem value="light">
            <Sun className="size-4" aria-hidden="true" />
            Light
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="dark">
            <Moon className="size-4" aria-hidden="true" />
            Dark
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="system">
            <Monitor className="size-4" aria-hidden="true" />
            System
          </DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
