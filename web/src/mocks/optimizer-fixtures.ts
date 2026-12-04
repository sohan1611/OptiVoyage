import type {
  Frontier,
  FrontierRequest,
  Job,
  JobAccepted,
  JobEvent,
  PlanRequest,
  PlanResponse,
} from '@/api/types';
import { mockPlan } from './fixtures';

export const plans = new Map<string, PlanResponse>();
export const frontiers = new Map<string, Frontier>();
const jobs = new Map<
  string,
  { job: Job; started: number; complete: () => string }
>();
const streams = new Set<() => void>();
let sequence = 0;

export function mockFrontier(
  input: FrontierRequest,
  id = 'mock-frontier',
): Frontier {
  const points = input.risk_aversions.flatMap((risk_aversion) =>
    (input.budget_multipliers ?? [1]).map((multiplier) => {
      const plan = mockPlan({
        ...input,
        budget: input.budget * multiplier,
        risk_aversion,
        mode: 'exact',
      });
      plans.set(plan.plan_id, plan);
      return {
        risk_aversion,
        budget: plan.request.budget,
        spend: plan.metrics.spend,
        expected_profit: plan.metrics.expected_profit,
        var_95: plan.metrics.var_95 ?? 0,
        cvar_95: plan.metrics.cvar_95 ?? 0,
        prob_loss: plan.metrics.prob_loss ?? 0,
        plan_id: plan.plan_id,
        solver: plan.solver,
        empty_reason: plan.empty_reason,
      };
    }),
  );
  return {
    frontier_id: id,
    points,
    knee_index: Math.min(3, points.length - 1),
  };
}

export function createMockJob(
  input: PlanRequest | FrontierRequest,
  kind: 'exact_plan' | 'frontier',
): JobAccepted {
  const resultId = 'mock-frontier-' + String(sequence + 1);
  return createMockTask(kind, () => {
    if (kind === 'exact_plan') {
      const plan = mockPlan({ ...input, mode: 'exact' });
      plans.set(plan.plan_id, plan);
      return plan.plan_id;
    }
    const id = resultId;
    const frontier = mockFrontier(input as FrontierRequest, id);
    frontiers.set(id, frontier);
    return id;
  });
}

export function createMockTask(
  kind: Job['kind'],
  complete: () => string,
): JobAccepted {
  const id = 'mock-job-' + String(++sequence);
  jobs.set(id, {
    started: Date.now(),
    complete,
    job: {
      job_id: id,
      kind,
      status: 'queued',
      progress: 0,
      message:
        kind === 'backtest'
          ? 'Queued for rolling-origin backtest'
          : 'Queued for optimization',
      created_at: new Date().toISOString(),
      started_at: null,
      finished_at: null,
      result_type: null,
      result_id: null,
      error: null,
    },
  });
  return {
    job_id: id,
    status_url: '/api/v1/jobs/' + id,
    events_url: '/api/v1/jobs/' + id + '/events',
  };
}
/** Advances deterministic stages by elapsed time, without background workers. */
export function getMockJob(id: string): Job | undefined {
  const entry = jobs.get(id);
  if (!entry) return;
  const job = entry.job;
  if (
    job.status === 'canceled' ||
    job.status === 'succeeded' ||
    job.status === 'failed'
  )
    return job;
  const elapsed = Date.now() - entry.started;
  if (elapsed >= 4000) {
    job.started_at = new Date(entry.started + 400).toISOString();
    job.status = 'succeeded';
    job.progress = 1;
    job.message =
      job.kind === 'backtest' ? 'Backtest completed' : 'Optimization completed';
    job.finished_at = new Date(entry.started + 4000).toISOString();
    job.result_type =
      job.kind === 'backtest'
        ? 'backtest'
        : job.kind === 'frontier'
          ? 'frontier'
          : 'plan';
    job.result_id = entry.complete();
  } else if (elapsed >= 400) {
    job.status = 'running';
    job.started_at = new Date(entry.started + 400).toISOString();
    job.progress = elapsed >= 2800 ? 0.8 : elapsed >= 1400 ? 0.35 : 0;
    job.message =
      elapsed >= 2800
        ? 'Evaluating 10,000 scenarios'
        : elapsed >= 1400
          ? 'Solving portfolio'
          : 'Building scenarios';
  }
  return job;
}

export function cancelMockJob(id: string): 'missing' | 'finished' | 'canceled' {
  const job = getMockJob(id);
  if (!job) return 'missing';
  if (job.status !== 'queued' && job.status !== 'running') return 'finished';
  job.status = 'canceled';
  job.message =
    job.kind === 'backtest' ? 'Backtest cancelled' : 'Optimization cancelled';
  job.finished_at = new Date().toISOString();
  return 'canceled';
}

/** Streams named progress events and closes on terminal status or client disconnection. */
export function mockJobStream(id: string, signal: AbortSignal) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stop = () => {};
  let cancelStream = () => {};
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      let closed = false;
      const finish = (close: boolean) => {
        if (closed) return;
        closed = true;
        clearTimeout(timer);
        signal.removeEventListener('abort', stop);
        streams.delete(stop);
        if (close) controller.close();
      };
      stop = () => finish(true);
      cancelStream = () => finish(false);
      streams.add(stop);
      signal.addEventListener('abort', stop, { once: true });
      let last = '';
      const send = () => {
        if (closed) return;
        const job = getMockJob(id);
        if (!job) {
          stop();
          return;
        }
        const next = job.status + job.message;
        if (next !== last) {
          const event: JobEvent = {
            job_id: id,
            status: job.status,
            progress: job.progress,
            message: job.message,
            at: new Date().toISOString(),
            error: job.error ?? null,
          };
          const name =
            job.status === 'queued' || job.status === 'running'
              ? 'progress'
              : job.status;
          controller.enqueue(
            encoder.encode(
              'event: ' + name + '\ndata: ' + JSON.stringify(event) + '\n\n',
            ),
          );
          last = next;
        }
        if (
          job.status === 'succeeded' ||
          job.status === 'canceled' ||
          job.status === 'failed'
        )
          stop();
        else timer = setTimeout(send, 200);
      };
      if (signal.aborted) stop();
      else send();
    },
    cancel() {
      cancelStream();
    },
  });
}

export function resetOptimizerMocks() {
  for (const stop of streams) stop();
  plans.clear();
  frontiers.clear();
  jobs.clear();
  sequence = 0;
}
