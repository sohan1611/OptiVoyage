import { useEffect, useState } from 'react';
import { useServerHealth } from '@/api/health';

export function ServerWakeupBanner() {
  const health = useServerHealth();
  const [delayed, setDelayed] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setDelayed(true), 3_000);
    return () => window.clearTimeout(timer);
  }, []);
  if (!delayed || !health.isPending) return null;
  return (
    <div
      role="status"
      className="border-b border-info/20 bg-info-tint px-4 py-3 text-center text-sm text-ink"
    >
      Starting the demo server, this can take about a minute on free hosting
    </div>
  );
}
