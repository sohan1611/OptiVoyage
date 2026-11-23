import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError } from './client';
import type { BacktestInput, SimActionRequest, SimSession } from './types';

export const operationsKeys = {
  latest: ['backtest', 'latest'] as const,
  report: (id: string) => ['backtest', id] as const,
  session: (id: string) => ['simulation', id] as const,
};
export function useLatestBacktest() {
  return useQuery({
    queryKey: operationsKeys.latest,
    queryFn: ({ signal }) => api.latestBacktest(signal),
  });
}
export function useBacktest(id: string | undefined) {
  return useQuery({
    queryKey: operationsKeys.report(id ?? ''),
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.backtest(id!, signal),
  });
}
export function useCreateBacktest() {
  return useMutation({
    mutationFn: (body: BacktestInput) => api.createBacktest(body),
  });
}
export const weekDistance = (start: string, end: string) =>
  Math.round((Date.parse(end) - Date.parse(start)) / 604800000);

export function useSimSession(id: string) {
  return useQuery({
    queryKey: operationsKeys.session(id),
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.simSession(id, signal),
    retry: false,
  });
}

/** Advances the persisted clock in batches of at most eight weeks and refreshes conflicting state. */
export function useSimulation(
  planId: string,
  id: string,
  onSession: (id: string) => void,
) {
  const cache = useQueryClient();
  const session = useSimSession(id);
  const save = (current: SimSession) => {
    cache.setQueryData(operationsKeys.session(current.session_id), current);
  };
  const refresh = () =>
    cache.invalidateQueries({ queryKey: operationsKeys.session(id) });
  const reconcile = (error: Error) => {
    if (error instanceof ApiError && [404, 409].includes(error.status))
      void refresh();
  };
  const clock = useMutation({
    mutationFn: async (target: number | 'start') => {
      if (target === 'start') {
        const created = await api.createSimSession({
          plan_id: planId,
          seed: 42,
          start_week: null,
        });
        save(created);
        onSession(created.session_id);
        return created;
      }
      let current = cache.getQueryData<SimSession>(operationsKeys.session(id));
      if (!current) throw new Error('Load the session before advancing.');
      const destination = Math.min(
        target,
        weekDistance(current.start_week, current.end_week),
      );
      let remaining =
        destination - weekDistance(current.start_week, current.current_week);
      if (remaining < 0)
        throw new Error('The simulation clock only moves forward.');
      while (remaining > 0 && current.status !== 'finished') {
        current = await api.advanceSimSession(id, Math.min(8, remaining));
        save(current);
        const next =
          destination - weekDistance(current.start_week, current.current_week);
        if (next >= remaining)
          throw new Error(
            'The simulation clock did not advance. Reload the session.',
          );
        remaining = next;
      }
      return current;
    },
    onSuccess: save,
    onError: reconcile,
  });
  const revision = session.data?.current_week ?? '';
  const alerts = useQuery({
    queryKey: [...operationsKeys.session(id), 'alerts', revision],
    enabled: Boolean(session.data),
    queryFn: ({ signal }) => api.simAlerts(id, signal),
  });
  const timeline = useQuery({
    queryKey: [...operationsKeys.session(id), 'timeline', revision],
    enabled: Boolean(session.data),
    queryFn: ({ signal }) => api.simTimeline(id, signal),
  });
  const action = useMutation({
    mutationFn: (body: SimActionRequest) => api.applySimAction(id, body),
    onSuccess: async (result) => {
      cache.setQueryData<SimSession>(operationsKeys.session(id), (previous) =>
        previous ? { ...previous, kpis: result.kpis } : previous,
      );
      await Promise.all(
        ['alerts', 'timeline', 'pickup'].map((resource) =>
          cache.invalidateQueries({
            queryKey: [...operationsKeys.session(id), resource],
          }),
        ),
      );
    },
    onError: reconcile,
  });
  return { session, clock, alerts, timeline, action, id };
}
export function usePickup(
  session: SimSession | undefined,
  product: string,
  week: string,
) {
  const id = session?.session_id ?? '';
  return useQuery({
    queryKey: [
      ...operationsKeys.session(id),
      'pickup',
      product,
      week,
      session?.current_week,
    ],
    enabled: Boolean(id && product && week),
    queryFn: ({ signal }) => api.simPickup(id, product, week, signal),
  });
}
