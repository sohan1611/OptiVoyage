import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';
import { api } from './client';
import { recheckMissingPlan } from './planning-store';
import type { CalendarParams, PlanReportFormat } from './types';

async function readForPlan<T>(
  cache: QueryClient,
  id: string | undefined,
  read: () => Promise<T>,
) {
  try {
    return await read();
  } catch (error) {
    if (id) await recheckMissingPlan(cache, id, error);
    throw error;
  }
}

export function useProcurementCalendar(
  params: CalendarParams,
  enabled: boolean,
) {
  const cache = useQueryClient();
  return useQuery({
    queryKey: ['procurement-calendar', params],
    queryFn: ({ signal }) =>
      readForPlan(cache, params.plan_id, () => api.calendar(params, signal)),
    enabled,
  });
}

export function usePlanFinancials(id: string | undefined) {
  const cache = useQueryClient();
  return useQuery({
    queryKey: ['plan-financials', id],
    queryFn: ({ signal }) =>
      readForPlan(cache, id, () => api.financials(id!, signal)),
    enabled: Boolean(id),
  });
}

export function usePlanReport() {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: ({ id, format }: { id: string; format: PlanReportFormat }) =>
      api.planReport(id, format),
    onError: (error, { id }) => recheckMissingPlan(cache, id, error),
  });
}
