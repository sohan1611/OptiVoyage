import { useIdentity } from '@/api/identity';
import { useState, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from './theme-provider';
import { TooltipProvider } from '@/components/ui/tooltip';
import { Toaster } from '@/components/ui/sonner';
import { ServerWakeupBanner } from '@/components/layout/server-wakeup-banner';
export function Providers({ children }: { children: ReactNode }) {
  const session = useIdentity((state) => state.session);
  return <WorkspaceProviders key={session}>{children}</WorkspaceProviders>;
}

function WorkspaceProviders({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: false,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <TooltipProvider delayDuration={250}>
          <ServerWakeupBanner />
          {children}
          <Toaster />
        </TooltipProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
