import { useMeta } from './hooks';
import type { AccountsCapability, Capability, CapabilityKey } from './types';

/** Reads one capability from `/meta`; features count as available until the server says otherwise. */
export function useCapability(key: CapabilityKey): Capability | undefined {
  const meta = useMeta();
  return meta.data?.capabilities[key];
}

export function useAccountsCapability(): AccountsCapability | undefined {
  const capability = useMeta().data?.capabilities.accounts;
  if (capability && 'signup_available' in capability) return capability;
}

export const isUnavailable = (capability: Capability | undefined) =>
  capability?.available === false;
