import { useEffect, useRef, useState, type FormEvent } from 'react';
import { toast } from 'sonner';
import { api } from '@/api/client';
import {
  clearAccountSession,
  setAccountSession,
  useIdentity,
  type AccountSignInMethod,
} from '@/api/identity';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { GoogleButton } from './google-button';

const actions = {
  'sign-in': {
    title: 'Sign in',
    description: 'Sign in to your workspace.',
    pending: 'Signing in…',
  },
  register: {
    title: 'Create account',
    description:
      'Create a personal workspace. For email sign-up, use a password of at least 10 characters.',
    pending: 'Creating account…',
  },
  password: {
    title: 'Change password',
    description:
      'Use a new password of at least 10 characters. Changing it signs you out of all sessions.',
    pending: 'Changing password…',
  },
  'set-password': {
    title: 'Set a password',
    description:
      'Use at least 10 characters. Setting a password signs you out of all sessions.',
    pending: 'Setting password…',
  },
};

export type AccountAction = keyof typeof actions;

export function AccountDialog({
  action,
  googleClientId,
  onClose,
  onReturnFocus,
  onComplete,
}: {
  action: AccountAction;
  googleClientId?: string | null;
  onClose: () => void;
  onReturnFocus: () => void;
  onComplete: () => void;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const active = useRef<AbortController | undefined>(undefined);
  const emailInput = useRef<HTMLInputElement>(null);
  useEffect(() => () => active.current?.abort(), []);
  const copy = actions[action];
  const passwordAction = action === 'password' || action === 'set-password';

  const run = async (request: (signal: AbortSignal) => Promise<void>) => {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    setError('');
    try {
      await request(controller.signal);
    } catch (issue) {
      if (!controller.signal.aborted)
        setError(
          issue instanceof Error
            ? issue.message
            : 'The account request failed. Try again.',
        );
    } finally {
      if (!controller.signal.aborted) setPending(false);
      active.current = undefined;
    }
  };

  const signIn = (
    method: AccountSignInMethod,
    authenticate: (signal: AbortSignal) => ReturnType<typeof api.loginAccount>,
  ) =>
    run(async (signal) => {
      const identity = useIdentity.getState().session;
      const session = await authenticate(signal);
      if (signal.aborted || useIdentity.getState().session !== identity) return;
      setAccountSession(session, method);
      onComplete();
    });

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (active.current) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const field = (name: string) => {
      const value = fields.get(name);
      return typeof value === 'string' ? value : '';
    };
    for (const input of form.querySelectorAll<HTMLInputElement>(
      'input[type="password"]',
    ))
      input.value = '';

    if (passwordAction) {
      return run(async (signal) => {
        const identity = useIdentity.getState().session;
        await api.changeAccountPassword(
          {
            current_password:
              action === 'password' ? field('current_password') : undefined,
            new_password: field('new_password'),
          },
          signal,
        );
        if (signal.aborted || useIdentity.getState().session !== identity)
          return;
        clearAccountSession();
        toast.success(
          action === 'set-password'
            ? 'Password set. Sign in again to continue.'
            : 'Password changed. Sign in with your new password.',
        );
        onComplete();
      });
    }

    const authenticate =
      action === 'register' ? api.registerAccount : api.loginAccount;
    return signIn('password', (signal) =>
      authenticate(
        { email: field('email').trim(), password: field('password') },
        signal,
      ),
    );
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent
        onOpenAutoFocus={(event) => {
          if (emailInput.current) {
            event.preventDefault();
            emailInput.current.focus();
          }
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          onReturnFocus();
        }}
      >
        <DialogTitle>{copy.title}</DialogTitle>
        <DialogDescription>{copy.description}</DialogDescription>
        {!passwordAction && googleClientId && (
          <GoogleButton
            clientId={googleClientId}
            disabled={pending}
            onCredential={(credential) => {
              void signIn('google', (signal) =>
                api.loginGoogle(credential, signal),
              );
            }}
          />
        )}
        <form
          className="space-y-4"
          onSubmit={(event) => void submit(event)}
          aria-busy={pending}
        >
          {passwordAction ? (
            <div className="space-y-4">
              {action === 'password' && (
                <div className="space-y-2">
                  <Label htmlFor="current-password">Current password</Label>
                  <Input
                    id="current-password"
                    type="password"
                    name="current_password"
                    autoComplete="current-password"
                    maxLength={1024}
                    required
                  />
                </div>
              )}
              <div className="space-y-2">
                <Label htmlFor="new-password">New password</Label>
                <Input
                  id="new-password"
                  type="password"
                  name="new_password"
                  autoComplete="new-password"
                  maxLength={1024}
                  required
                />
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="account-email">Email</Label>
                <Input
                  id="account-email"
                  ref={emailInput}
                  type="email"
                  name="email"
                  autoComplete="username"
                  maxLength={254}
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="account-password">Password</Label>
                <Input
                  id="account-password"
                  type="password"
                  name="password"
                  autoComplete={
                    action === 'register' ? 'new-password' : 'current-password'
                  }
                  maxLength={1024}
                  required
                />
              </div>
            </div>
          )}
          {error && (
            <p
              role="alert"
              className="border-l-2 border-destructive pl-3 text-sm wrap-anywhere text-destructive"
            >
              {error}
            </p>
          )}
          <DialogFooter>
            <Button type="submit" disabled={pending}>
              {pending ? copy.pending : copy.title}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
