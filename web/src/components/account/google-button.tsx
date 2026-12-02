import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { useTheme } from '@/app/theme-context';

type GoogleIdentity = {
  initialize: (options: {
    client_id: string;
    callback: (response: { credential: string }) => void;
  }) => void;
  renderButton: (
    element: HTMLElement,
    options: {
      theme: 'outline' | 'filled_black';
      text: 'signin_with';
      width: number;
    },
  ) => void;
};

declare global {
  interface Window {
    google?: { accounts: { id: GoogleIdentity } };
  }
}

const gisUrl = 'https://accounts.google.com/gsi/client';
let loading: Promise<GoogleIdentity> | undefined;

function loadGoogleIdentity(): Promise<GoogleIdentity> {
  const loaded = window.google?.accounts?.id;
  if (loaded) return Promise.resolve(loaded);

  loading ??= new Promise<GoogleIdentity>((resolve, reject) => {
    const script = document.createElement('script');
    script.src = gisUrl;
    script.async = true;

    const failed = () => {
      script.remove();
      reject(new Error('Google Identity Services could not load.'));
    };
    const timeout = window.setTimeout(failed, 10_000);
    script.onload = () => {
      window.clearTimeout(timeout);
      const identity = window.google?.accounts?.id;
      if (identity) resolve(identity);
      else failed();
    };
    script.onerror = () => {
      window.clearTimeout(timeout);
      failed();
    };
    document.head.append(script);
  }).catch((issue: unknown) => {
    loading = undefined;
    throw issue;
  });
  return loading;
}

export function GoogleButton({
  clientId,
  disabled,
  onCredential,
}: {
  clientId: string;
  disabled: boolean;
  onCredential: (credential: string) => void;
}) {
  const { resolvedTheme } = useTheme();
  const host = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'unavailable'>(
    'loading',
  );
  const acceptCredential = useEffectEvent(onCredential);

  useEffect(() => {
    const target = host.current;
    if (!target) return;
    let active = true;
    void loadGoogleIdentity()
      .then((google) => {
        if (!active) return;
        google.initialize({
          client_id: clientId,
          callback: ({ credential }) => {
            if (active) acceptCredential(credential);
          },
        });
        google.renderButton(target, {
          theme: resolvedTheme === 'dark' ? 'filled_black' : 'outline',
          text: 'signin_with',
          width: Math.min(target.clientWidth || 240, 280),
        });
        setStatus('ready');
      })
      .catch(() => {
        if (active) {
          target.replaceChildren();
          setStatus('unavailable');
        }
      });
    return () => {
      active = false;
      target.replaceChildren();
    };
  }, [clientId, resolvedTheme]);

  return (
    <div className="space-y-3">
      <div ref={host} className="flex justify-center" inert={disabled} />
      {status === 'ready' && (
        <div className="flex items-center gap-3 text-xs text-subtle">
          <span className="h-px flex-1 bg-border" aria-hidden="true" />
          or
          <span className="h-px flex-1 bg-border" aria-hidden="true" />
        </div>
      )}
      {status === 'unavailable' && (
        <p role="status" className="text-sm text-subtle">
          Google sign-in is unavailable. You can still sign in with email.
        </p>
      )}
    </div>
  );
}
