import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api } from '@/api/client';
import { useAccountsCapability } from '@/api/capabilities';
import {
  AccountDialog,
  type AccountAction,
} from '@/components/account/account-dialog';
import {
  clearAccountSession,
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
import { Database, Settings, UserRound } from 'lucide-react';
import { CircleHelp, Search } from 'lucide-react';
import { useTheme } from '@/app/theme-context';
import { ThemeIcon } from '@/components/layout/theme-icon';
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
  const accounts = useAccountsCapability();
  const mode = useIdentity((state) => state.mode);
  const signIn = useIdentity((state) => state.signIn);
  const signedInWith = useIdentity((state) => state.signInMethod);
  const [dialog, setDialog] = useState<AccountAction | 'token'>();
  const [signingOut, setSigningOut] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuReturn = useRef<HTMLElement>(null);
  const dialogReturn = useRef<HTMLElement>(null);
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
  const available = accounts?.available === true;
  const signedIntoAccount = me?.auth_mode === 'accounts' && me.signed_in;
  const signInMethods = me?.sign_in_methods ?? [];
  const hasGoogle = signInMethods.includes('google');
  const hasPassword = signInMethods.includes('password');
  const googleOnly = hasGoogle && !hasPassword;
  const method =
    signInMethods.find((candidate) => candidate === signedInWith) ??
    (signInMethods.length === 1 ? signInMethods[0] : undefined);
  const tokenMode = mode === 'token' && !available;
  const showDialog = (
    action?: AccountAction | 'token',
    origin?: HTMLElement | null,
  ) => {
    if (action)
      dialogReturn.current = origin ?? menuReturn.current ?? account.current;
    setDraft('');
    setDialog(action);
  };
  const returnFocus = () => {
    (dialogReturn.current?.isConnected
      ? dialogReturn.current
      : account.current
    )?.focus();
    dialogReturn.current = null;
  };
  const focusAccount = () =>
    requestAnimationFrame(() =>
      document
        .querySelector<HTMLButtonElement>('[data-account-trigger]')
        ?.focus(),
    );
  const complete = () => {
    showDialog();
    focusAccount();
  };
  const signOut = async () => {
    if (signingOut) return;
    const { session } = useIdentity.getState();
    setSigningOut(true);
    let revoked = true;
    try {
      await api.logoutAccount();
    } catch {
      revoked = false;
    }
    if (useIdentity.getState().session !== session) return;
    clearAccountSession();
    setSigningOut(false);
    focusAccount();
    if (!revoked)
      toast.warning(
        'Signed out in this tab. The server could not confirm sign-out.',
      );
  };
  return (
    <>
      {signIn && (available || tokenMode) && (
        <Button
          ref={prompt}
          type="button"
          size="sm"
          variant="outline"
          onClick={() =>
            showDialog(available ? 'sign-in' : 'token', prompt.current)
          }
        >
          {signIn === 'expired' ? 'Sign in again' : 'Sign in'}
        </Button>
      )}
      <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
        <DropdownMenuTrigger
          ref={account}
          data-account-trigger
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
                {signedIntoAccount ? (me.email ?? me.user) : me.user} ·{' '}
                {roleLabel[me.role]}
              </p>
              <p className="text-xs font-normal text-subtle">
                {signedIntoAccount ? 'Workspace' : 'Tenant'} {me.tenant}
              </p>
              {signedIntoAccount && (hasGoogle || hasPassword) && (
                <p className="text-xs font-normal text-subtle">
                  {method === 'google'
                    ? 'Signed in with Google'
                    : method === 'password'
                      ? 'Signed in with a password'
                      : 'Google and password sign-in enabled'}
                </p>
              )}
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
          {error && !(tokenMode && signIn) && (
            <DropdownMenuItem onSelect={() => void refetch()}>
              Retry identity
            </DropdownMenuItem>
          )}
          {me?.demo_identity && (mode === 'off' || mode === 'accounts') && (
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
          {signedIntoAccount ? (
            <>
              <DropdownMenuItem
                onSelect={() =>
                  showDialog(googleOnly ? 'set-password' : 'password')
                }
              >
                {googleOnly ? 'Set a password' : 'Change password'}
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={signingOut}
                onSelect={() => void signOut()}
              >
                Sign out
              </DropdownMenuItem>
            </>
          ) : available ? (
            <>
              <DropdownMenuItem onSelect={() => showDialog('sign-in')}>
                Sign in
              </DropdownMenuItem>
              {accounts.signup_available ? (
                <DropdownMenuItem onSelect={() => showDialog('register')}>
                  Create account
                </DropdownMenuItem>
              ) : (
                <DropdownMenuLabel className="text-xs font-normal text-subtle">
                  Public sign-up is disabled.
                </DropdownMenuLabel>
              )}
            </>
          ) : (
            (accounts || mode === 'accounts') && (
              <DropdownMenuLabel className="space-y-1 text-xs font-normal text-subtle">
                <p>{accounts?.reason ?? 'Account sign-in is unavailable.'}</p>
                {accounts?.alternative && <p>{accounts.alternative}</p>}
              </DropdownMenuLabel>
            )
          )}
          {tokenMode &&
            (me ? (
              <DropdownMenuItem onSelect={() => setAccessToken('')}>
                Sign out
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem onSelect={() => showDialog('token')}>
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
              <ThemeIcon theme="light" />
              Light
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="dark">
              <ThemeIcon theme="dark" />
              Dark
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="system">
              <ThemeIcon theme="system" />
              System
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
      {dialog && dialog !== 'token' && (
        <AccountDialog
          key={dialog}
          action={dialog}
          googleClientId={
            accounts?.google_available ? accounts.google_client_id : null
          }
          onClose={() => showDialog()}
          onReturnFocus={returnFocus}
          onComplete={complete}
        />
      )}
      <Dialog
        open={dialog === 'token'}
        onOpenChange={(open) => {
          if (!open) showDialog();
        }}
      >
        <DialogContent
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            returnFocus();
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
                complete();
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
