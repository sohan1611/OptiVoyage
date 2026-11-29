import { isUnavailable } from '@/api/capabilities';
import type { Capability } from '@/api/types';

/** Shows why a feature is restricted on this deployment and what to use instead. */
export function CapabilityNotice({
  capability,
  feature,
}: {
  capability: Capability | undefined;
  feature: string;
}) {
  if (!isUnavailable(capability)) return null;
  return (
    <div
      role="note"
      aria-label={`${feature} unavailable`}
      className="rounded-md border border-warning/40 bg-warning-tint p-3 text-sm text-ink"
    >
      <p>
        <span className="font-medium">
          {feature} unavailable on this server.
        </span>{' '}
        {capability?.reason}
      </p>
      {capability?.alternative && (
        <p className="mt-1 text-subtle">Instead: {capability.alternative}</p>
      )}
    </div>
  );
}
