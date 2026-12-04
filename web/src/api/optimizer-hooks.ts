import { useEffect, useState } from 'react';
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { useJobPolling } from './identity';
import { usePermission } from './identity-hooks';
import { api, ApiError } from './client';
import { queryKeys } from './hooks';
import { cachedPlanMissing } from './planning-store';
import { rememberPlan } from '@/lib/plan-library';
import { isJobFinished, subscribeJob } from './job-events';
import { newIdempotencyKey } from './idempotency';
import { toPlanRequest } from './requests';
import type {
  FrontierInput,
  JobAccepted,
  JobEvent,
  MetaResponse,
  PlanInput,
  PlanRequest,
  PlanResponse,
} from './types';

export const optimizerKeys = {
  fast: (request: string | null) => ['fast-plan', request] as const,
  job: (id: string) => ['job', id] as const,
  frontier: (id: string) => ['frontier', id] as const,
};

/** Debounces all planning constraints together and retains the last estimate during refresh. */
export function useFastPlan(input: PlanInput, enabled = true) {
  const cache = useQueryClient();
  const requestKey = JSON.stringify(toPlanRequest({ ...input, mode: 'fast' }));
  const [settledKey, setSettledKey] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const timer = setTimeout(() => setSettledKey(requestKey), 250);
    return () => clearTimeout(timer);
  }, [requestKey, enabled]);
  const query = useQuery({
    queryKey: optimizerKeys.fast(settledKey),
    enabled: enabled && settledKey !== null,
    retry: false,
    queryFn: async ({ signal }) => {
      const dataset = cache.getQueryData<MetaResponse>(queryKeys.meta)?.dataset;
      const plan = await api.fastPlan(
        JSON.parse(settledKey!) as PlanRequest,
        signal,
      );
      if (cachedPlanMissing(cache, plan.plan_id))
        cache.setQueryData(queryKeys.plan(plan.plan_id), plan);
      rememberPlan(plan, dataset);
      return plan;
    },
    placeholderData: keepPreviousData,
  });
  return {
    ...query,
    data:
      query.data && !cachedPlanMissing(cache, query.data.plan_id)
        ? query.data
        : undefined,
    requestKey,
    isUpdating: enabled && (requestKey !== settledKey || query.isFetching),
  };
}

export function useExactPlan() {
  return useMutation({
    mutationFn: ({
      request,
    }: {
      request: PlanRequest;
      baseline: PlanResponse;
    }) => api.exactPlan(request, newIdempotencyKey()),
  });
}

export function useCreateFrontier() {
  return useMutation({
    mutationFn: (input: FrontierInput) =>
      api.createFrontier(input, newIdempotencyKey()),
  });
}

export function useFrontier(id: string | undefined) {
  return useQuery({
    queryKey: optimizerKeys.frontier(id ?? ''),
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.frontier(id!, signal),
  });
}

const jobExpired = (error: unknown) =>
  error instanceof ApiError && [404, 410].includes(error.status);

/** Tracks progress over SSE, refreshes result references on completion, and polls after stream failure. */
export function useJob(accepted: JobAccepted | undefined) {
  const cache = useQueryClient();
  const identityPolling = useJobPolling();
  const planWrite = usePermission('plan:write').allowed;
  const [pollingId, setPollingId] = useState<string | null>(null);
  const [event, setEvent] = useState<JobEvent>();
  const id = accepted?.job_id ?? '';
  const liveEvent = event?.job_id === id ? event : undefined;
  const query = useQuery({
    queryKey: optimizerKeys.job(id),
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.job(id, signal),
    refetchInterval: (query) =>
      id &&
      (identityPolling ||
        typeof EventSource === 'undefined' ||
        pollingId === id ||
        isJobFinished(liveEvent?.status)) &&
      !query.state.error &&
      !isJobFinished(query.state.data?.status)
        ? 1000
        : false,
    refetchIntervalInBackground: true,
  });
  const expired = jobExpired(query.error);
  const terminal = expired || isJobFinished(query.data?.status);
  const eventsUrl = accepted?.events_url;
  useEffect(() => {
    if (!id || !eventsUrl || terminal || identityPolling || pollingId === id)
      return;
    return subscribeJob(
      { job_id: id, events_url: eventsUrl, status_url: '' },
      (next) => {
        setEvent((previous) =>
          previous?.job_id === id &&
          (isJobFinished(previous.status) ||
            (!isJobFinished(next.status) && previous.progress > next.progress))
            ? previous
            : next,
        );
        if (isJobFinished(next.status))
          void cache.invalidateQueries({ queryKey: optimizerKeys.job(id) });
      },
      () => {
        setPollingId(id);
        void cache.invalidateQueries({ queryKey: optimizerKeys.job(id) });
      },
    );
  }, [id, eventsUrl, terminal, cache, identityPolling, pollingId]);
  const cancel = useMutation({
    mutationFn: () => api.cancelJob(id),
    onSuccess: async () => {
      setEvent({
        job_id: id,
        status: 'canceled',
        progress: query.data?.progress ?? 0,
        message: 'Job cancelled',
        at: new Date().toISOString(),
        error: null,
      });
      await cache.invalidateQueries({ queryKey: optimizerKeys.job(id) });
    },
    onError: () => {
      // Completion can race with a cancellation request. Refresh its final state.
      void cache.invalidateQueries({ queryKey: optimizerKeys.job(id) });
    },
  });
  const progress = terminal
    ? query.data
    : liveEvent &&
        (isJobFinished(liveEvent.status) ||
          liveEvent.progress >= (query.data?.progress ?? 0))
      ? liveEvent
      : query.data;
  return {
    ...query,
    error: expired ? null : query.error,
    expired,
    progress,
    cancel,
    isRunning: Boolean(id) && !expired && !isJobFinished(progress?.status),
    retryWatching: () => {
      setPollingId(id);
      void query.refetch();
    },
    polling:
      identityPolling || typeof EventSource === 'undefined' || pollingId === id,
    canCancel: planWrite,
  };
}
