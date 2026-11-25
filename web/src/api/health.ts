import { useQuery } from '@tanstack/react-query';
import { api } from './client';

/** One initial health request, retrying through a sleeping host's startup responses. */
export function useServerHealth() {
  return useQuery({
    queryKey: ['server-health'],
    queryFn: ({ signal }) => api.health(signal),
    staleTime: Infinity,
    gcTime: Infinity,
    retry: true,
    retryDelay: 2_000,
    refetchOnWindowFocus: false,
  });
}
