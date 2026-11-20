import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import type { BacktestRequest, SimActionRequest, SimSession } from './types';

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
    mutationFn: (body: BacktestRequest) => api.createBacktest(body),
  });
}
export const weekDistance = (start: string, end: string) =>
  Math.round((Date.parse(end) - Date.parse(start)) / 604800000);

/** Writes clock changes and server-returned KPIs into the shared session cache. */
export function useSimulation(planId: string) {
  const cache = useQueryClient();
  const [id, setId] = useState('');
  const save = (session: SimSession) => {
    cache.setQueryData(operationsKeys.session(session.session_id), session);
    setId(session.session_id);
  };
  const session = useQuery({
    queryKey: operationsKeys.session(id),
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.simSession(id, signal),
  });
  const clock = useMutation({
    mutationFn: async (target: number | 'start') => {
      let current = session.data;
      // The weekly API only moves forward; rewinding starts the same seeded scenario.
      if (
        !current ||
        target === 'start' ||
        target < weekDistance(current.start_week, current.current_week)
      ) {
        current = await api.createSimSession({
          plan_id: planId,
          seed: 42,
          start_week: null,
        });
        save(current);
      }
      const destination = target === 'start' ? 0 : target;
      let remaining =
        Math.min(
          destination,
          weekDistance(current.start_week, current.end_week),
        ) - weekDistance(current.start_week, current.current_week);
      while (remaining > 0) {
        current = await api.advanceSimSession(
          current.session_id,
          Math.min(8, remaining),
        );
        save(current);
        const next =
          destination - weekDistance(current.start_week, current.current_week);
        if (next >= remaining || current.status === 'finished') break;
        remaining = next;
      }
      return current;
    },
    onSuccess: save,
  });
  const revision = session.data?.current_week ?? '';
  const alerts = useQuery({
    queryKey: [...operationsKeys.session(id), 'alerts', revision],
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.simAlerts(id, signal),
  });
  const timeline = useQuery({
    queryKey: [...operationsKeys.session(id), 'timeline', revision],
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.simTimeline(id, signal),
  });
  const action = useMutation({
    mutationFn: (body: SimActionRequest) => api.applySimAction(id, body),
    onSuccess: async (result) => {
      cache.setQueryData<SimSession>(operationsKeys.session(id), (previous) =>
        previous ? { ...previous, kpis: result.kpis } : previous,
      );
      await Promise.all([
        cache.invalidateQueries({
          queryKey: [...operationsKeys.session(id), 'alerts'],
        }),
        cache.invalidateQueries({
          queryKey: [...operationsKeys.session(id), 'timeline'],
        }),
        cache.invalidateQueries({
          queryKey: [...operationsKeys.session(id), 'pickup'],
        }),
      ]);
    },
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
