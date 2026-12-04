import { Link } from '@tanstack/react-router';
import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { Amount } from '@/components/ui/amount';
import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useMeta } from '@/api/hooks';
import { usePlanningStore, useSelectedPlan } from '@/api/planning-store';
import { useJob } from '@/api/optimizer-hooks';
import { useJobSession } from '@/api/job-session';
import { temporaryStorage } from '@/lib/provenance';
import {
  operationsKeys,
  useBacktest,
  useCreateBacktest,
  useLatestBacktest,
} from '@/api/operations-hooks';
import { PageHeader } from '@/components/layout/page-header';
import { JobProgress } from '@/components/optimizer/job-progress';
import { isUnavailable, useCapability } from '@/api/capabilities';
import { CapabilityNotice } from '@/components/ui/capability-notice';

import { ProofDownloads, ProofMethodology } from '@/components/proof/downloads';
import { ProofResults } from '@/components/proof/results';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import { ErrorCard } from '@/components/ui/error-card';

export default function Proof() {
  const cache = useQueryClient();
  const latest = useLatestBacktest();
  const planWrite = usePermission('plan:write');
  const create = useCreateBacktest();
  const freshBacktest = useCapability('fresh_backtest');
  const metadata = useMeta();
  const budget = usePlanningStore((state) => state.budget);
  const selected = useSelectedPlan();
  const selectedBudget = selected.missing
    ? undefined
    : selected.query.data?.request.budget;
  const { accepted, remember } = useJobSession('backtest');
  const tracker = useJob(accepted);
  const report = useBacktest(
    tracker.data?.status === 'succeeded'
      ? (tracker.data.result_id ?? undefined)
      : undefined,
  );
  useEffect(() => {
    if (report.data) cache.setQueryData(operationsKeys.latest, report.data);
  }, [report.data, cache]);
  const run = () => {
    if (
      !planWrite.allowed ||
      create.isPending ||
      tracker.isRunning ||
      isUnavailable(freshBacktest)
    )
      return;
    create.mutate(
      {
        budget:
          selectedBudget ??
          budget ??
          metadata.data?.default_budget ??
          50_000_000,
        seed: 42,
        risk_aversion: 0.5,
        strategies: [
          'naive_last_year',
          'proportional',
          'newsvendor_greedy',
          'optivoyage',
          'oracle',
        ],
      },
      { onSuccess: (job) => remember(job) },
    );
  };
  const data = report.data ?? latest.data;
  const decisionLead = data?.request.decision_lead_weeks;
  const dataset = metadata.data?.dataset.simulated
    ? metadata.data.dataset
    : undefined;
  const demoScale =
    dataset?.preset === 'tiny' || metadata.data?.build.profile === 'free';
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Prove / Show the difference"
        title="Proof"
        description="Simulated market — results until TBO data is connected"
        actions={
          <>
            <Button
              disabled={
                !planWrite.allowed ||
                create.isPending ||
                tracker.isRunning ||
                isUnavailable(freshBacktest)
              }
              onClick={run}
            >
              Run backtest
            </Button>
            {data && <ProofDownloads report={data} />}
          </>
        }
      />
      <PermissionNotice reason={planWrite.reason} />
      <CapabilityNotice capability={freshBacktest} feature="Fresh backtests" />
      {data && (
        <div className="space-y-1 text-sm text-subtle">
          <p>{temporaryStorage}</p>
          <p>
            {dataset
              ? dataset.source + ' · ' + dataset.preset + ' preset'
              : 'Simulated dataset · preset unavailable'}
          </p>
          {demoScale && (
            <p>
              Demo-scale backtest. See the{' '}
              <Link
                to="/"
                hash="proof"
                className="font-medium text-info underline underline-offset-4"
              >
                published benchmark methodology
              </Link>{' '}
              for the full evaluation.
            </p>
          )}
        </div>
      )}
      {data &&
        selectedBudget !== undefined &&
        data.request.budget !== selectedBudget && (
          <Card className="flex flex-wrap items-center gap-3 border-info/30 bg-info-tint p-3">
            <p role="status" className="min-w-0 text-sm text-ink">
              Results are for a backtest with a{' '}
              {<Amount value={data.request.budget} />} budget. Recompute for the
              selected plan’s {<Amount value={selectedBudget} />} budget.
            </p>
            <Button
              variant="outline"
              size="sm"
              disabled={
                !planWrite.allowed ||
                isUnavailable(freshBacktest) ||
                create.isPending ||
                tracker.isRunning
              }
              onClick={run}
            >
              Recompute backtest
            </Button>
          </Card>
        )}
      {create.isPending && (
        <QueryState
          label="backtest submission"
          error={null}
          retry={() => {
            if (!create.isPending) run();
          }}
          height={72}
        />
      )}
      {create.error && (
        <ErrorCard
          error={create.error}
          retry={run}
          retryLabel="Retry backtest"
        />
      )}
      {accepted && (
        <JobProgress
          key={accepted.job_id}
          accepted={accepted}
          tracker={tracker}
          title="Backtest progress"
          restart={run}
        />
      )}
      {tracker.error && (
        <ErrorCard
          error={tracker.error}
          retry={tracker.retryWatching}
          retryLabel="Retry job status"
        />
      )}
      {tracker.data?.status === 'succeeded' && report.isLoading && (
        <QueryState
          label="backtest report"
          error={null}
          retry={() => void report.refetch()}
          height={72}
        />
      )}
      {accepted && tracker.progress?.status === 'failed' && (
        <ErrorCard
          error={
            new Error(tracker.data?.error?.detail ?? tracker.progress.message)
          }
          retry={run}
          retryLabel="Retry backtest"
        />
      )}
      {accepted && tracker.progress?.status === 'canceled' && (
        <p role="status" className="text-sm text-subtle">
          Backtest cancelled. Run again to create a new report.
        </p>
      )}
      {report.error && (
        <ErrorCard
          error={report.error}
          retry={() => void report.refetch()}
          retryLabel="Retry report"
        />
      )}
      {data ? (
        data.results.length ? (
          <ProofResults report={data} />
        ) : (
          <EmptyState
            title="No seasonal results"
            description="Run another backtest to compare strategies across seasons."
          />
        )
      ) : latest.isPending || latest.error ? (
        <QueryState
          label="latest backtest"
          error={latest.error}
          retry={() => void latest.refetch()}
        />
      ) : (
        <EmptyState
          title="Run the backtest"
          description="Run a backtest to compare equal-budget strategies against realized demand."
        />
      )}
      <Card appearance="section">
        <h2 className="text-lg font-semibold tracking-tight">How we test</h2>
        <div className="mt-4 grid gap-5 text-sm leading-relaxed text-subtle md:grid-cols-3">
          <p>
            <strong className="text-foreground">Rolling origins.</strong>{' '}
            {decisionLead === undefined ? (
              'Each decision precedes the first travel Monday.'
            ) : (
              <>
                Each decision was {decisionLead} weeks before the first travel
                Monday.
              </>
            )}{' '}
            Forecasts use only information available at that decision.
          </p>
          <p>
            <strong className="text-foreground">Equal budget.</strong> Every
            strategy gets the same maximum spend, inventory opportunities and
            evaluation period.
          </p>
          <p>
            <strong className="text-foreground">Ground truth.</strong> We score
            profit and missed sales against the simulated market’s realized
            demand. The oracle sees that demand in advance and provides a
            hindsight ceiling.
          </p>
        </div>
        {data && <ProofMethodology report={data} />}
      </Card>
    </div>
  );
}
