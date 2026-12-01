import { useEffect, useRef, useState, type FormEvent } from 'react';
import { toast } from 'sonner';
import { api } from '@/api/client';
import {
  clearAccountSession,
  setAccountSession,
  useIdentity,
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

const actions = {
  'sign-in': {
    title: 'Sign in',
    description: 'Enter the email and password for your workspace.',
    pending: 'Signing in…',
  },
  register: {
    title: 'Create account',
    description:
      'Create a personal workspace. Use a password of at least 10 characters.',
    pending: 'Creating account…',
  },
  password: {
    title: 'Change password',
    description:
      'Use a new password of at least 10 characters. Changing it signs you out of all sessions.',
    pending: 'Changing password…',
  },
};

export type AccountAction = keyof typeof actions;

export function AccountDialog({
  action,
  onClose,
  onReturnFocus,
  onComplete,
}: {
  action: AccountAction;
  onClose: () => void;
  onReturnFocus: () => void;
  onComplete: () => void;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const active = useRef<AbortController | undefined>(undefined);
  useEffect(() => () => active.current?.abort(), []);
  const copy = actions[action];
  const changingPassword = action === 'password';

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

    const controller = new AbortController();
    const identity = useIdentity.getState().session;
    active.current = controller;
    setPending(true);
    setError('');
    try {
      if (changingPassword) {
        await api.changeAccountPassword(
          {
            current_password: field('current_password'),
            new_password: field('new_password'),
          },
          controller.signal,
        );
        if (
          controller.signal.aborted ||
          useIdentity.getState().session !== identity
        )
          return;
        clearAccountSession();
        toast.success('Password changed. Sign in with your new password.');
      } else {
        const authenticate =
          action === 'register' ? api.registerAccount : api.loginAccount;
        const session = await authenticate(
          {
            email: field('email').trim(),
            password: field('password'),
          },
          controller.signal,
        );
        if (
          controller.signal.aborted ||
          useIdentity.getState().session !== identity
        )
          return;
        setAccountSession(session);
      }
      onComplete();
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

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          onReturnFocus();
        }}
      >
        <DialogTitle>{copy.title}</DialogTitle>
        <DialogDescription>{copy.description}</DialogDescription>
        <form
          className="space-y-4"
          onSubmit={(event) => void submit(event)}
          aria-busy={pending}
        >
          {changingPassword ? (
            <div className="space-y-4">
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
