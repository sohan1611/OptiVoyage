import { useSyncExternalStore } from 'react';
import { useServerHealth } from '@/api/health';
import {
  hasSlowRequests,
  subscribeToSlowRequests,
} from '@/api/request-transport';

export function ServerWakeupBanner() {
  useServerHealth();
  const slow = useSyncExternalStore(
    subscribeToSlowRequests,
    hasSlowRequests,
    hasSlowRequests,
  );
  if (!slow) return null;
  return (
    <div
      role="status"
      className="border-b border-info/20 bg-info-tint px-4 py-3 text-center text-sm text-ink"
    >
      Waking the demo server (free host, can take up to a minute)
    </div>
  );
}
