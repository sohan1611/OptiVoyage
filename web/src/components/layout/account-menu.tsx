import { useEffect, useRef, useState } from 'react';
import {
  isRole,
  roleLabel,
  roles,
  setAccessToken,
  setDemoRole,
  useIdentity,
} from '@/api/identity';
import { useMe } from '@/api/identity-hooks';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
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

export const openAccountEvent = 'optivoyage:open-account';

/** Opens workspace identity, help and appearance controls. */
export function AccountMenu() {
  const { theme, setTheme } = useTheme();
  const { data: me, error, refetch } = useMe();
  const mode = useIdentity((state) => state.mode);
  const signIn = useIdentity((state) => state.signIn);
  const [open, setOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuReturn = useRef<HTMLElement>(null);
  useEffect(() => {
    const showMenu = () => {
      if (document.activeElement instanceof HTMLElement)
        menuReturn.current = document.activeElement;
      setMenuOpen(true);
    };
    window.addEventListener(openAccountEvent, showMenu);
    return () => window.removeEventListener(openAccountEvent, showMenu);
  }, []);
  const [draft, setDraft] = useState('');
  const account = useRef<HTMLButtonElement>(null);
  const prompt = useRef<HTMLButtonElement>(null);
  const showDialog = (visible: boolean) => {
    setDraft('');
    setOpen(visible);
  };
  return (
    <>
      {signIn && (
        <Button
          ref={prompt}
          type="button"
          size="sm"
          variant="outline"
          onClick={() => showDialog(true)}
        >
          {signIn === 'expired' ? 'Sign in again' : 'Sign in'}
        </Button>
      )}
      <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
        <DropdownMenuTrigger
          ref={account}
          aria-label="Account and appearance"
          className="inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-md border border-input px-2 text-xs font-medium hover:bg-linen"
        >
          <UserRound className="size-4 max-[379px]:hidden" aria-hidden="true" />
          Account
        </DropdownMenuTrigger>
        <DropdownMenuContent
          align="end"
          className="max-w-[calc(100vw-2rem)] min-w-56"
          onCloseAutoFocus={(event) => {
            if (!menuReturn.current) return;
            event.preventDefault();
            menuReturn.current.focus();
            menuReturn.current = null;
          }}
        >
          {me ? (
            <DropdownMenuLabel className="space-y-1 break-words">
              <p>
                {me.user} · {roleLabel[me.role]}
              </p>
              <p className="text-xs font-normal text-subtle">
                Tenant {me.tenant}
              </p>
            </DropdownMenuLabel>
          ) : (
            <DropdownMenuLabel>
              {signIn
                ? 'Sign-in required'
                : error
                  ? 'Identity unavailable'
                  : 'Checking identity…'}
            </DropdownMenuLabel>
          )}
          {error && !signIn && (
            <DropdownMenuItem onSelect={() => void refetch()}>
              Retry identity
            </DropdownMenuItem>
          )}
          {mode === 'off' && me && (
            <>
              <DropdownMenuLabel>
                Demo role
                <p className="text-xs font-normal text-subtle">
                  Demo identity — not authentication
                </p>
              </DropdownMenuLabel>
              <DropdownMenuRadioGroup
                aria-label="Demo role"
                value={me.role}
                onValueChange={(value) => {
                  if (isRole(value)) setDemoRole(value);
                }}
              >
                {roles.map((role) => (
                  <DropdownMenuRadioItem value={role} key={role}>
                    {roleLabel[role]}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </>
          )}
          {mode === 'token' &&
            (me ? (
              <DropdownMenuItem onSelect={() => setAccessToken('')}>
                Sign out
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem onSelect={() => showDialog(true)}>
                Sign in with access token
              </DropdownMenuItem>
            ))}
          <DropdownMenuSeparator />
          <DropdownMenuItem
            onSelect={() =>
              window.dispatchEvent(
                new CustomEvent(openSwitcherEvent, {
                  detail: menuReturn.current ?? account.current,
                }),
              )
            }
          >
            <Search className="size-4" aria-hidden="true" />
            Switch page
            <span className="ml-auto text-xs text-subtle">Ctrl+K</span>
          </DropdownMenuItem>
          <DropdownMenuItem
            onSelect={() =>
              window.dispatchEvent(
                new CustomEvent(openHelpEvent, {
                  detail: menuReturn.current ?? account.current,
                }),
              )
            }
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
      <Dialog open={open} onOpenChange={showDialog}>
        <DialogContent
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            (prompt.current ?? account.current)?.focus();
          }}
        >
          <DialogTitle>Sign in with access token</DialogTitle>
          <DialogDescription>
            {signIn === 'expired'
              ? 'Your access token was rejected or expired. Enter a valid token to continue.'
              : 'Enter the access token for your workspace. It is stored for this browser tab.'}
          </DialogDescription>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (draft.trim()) {
                setAccessToken(draft.trim());
                showDialog(false);
              }
            }}
          >
            <div className="space-y-2">
              <Label htmlFor="access-token">Access token</Label>
              <Input
                id="access-token"
                type="password"
                autoComplete="off"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                required
              />
            </div>
            <DialogFooter>
              <Button type="submit" disabled={!draft.trim()}>
                Sign in
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
