import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useMeta } from '@/api/hooks';
import { usePlanningStore } from '@/api/planning-store';
import { useJob } from '@/api/optimizer-hooks';
import {
  operationsKeys,
  useBacktest,
  useCreateBacktest,
  useLatestBacktest,
} from '@/api/operations-hooks';
import type { JobAccepted } from '@/api/types';
import { PageHeader } from '@/components/layout/page-header';
import { JobProgress } from '@/components/optimizer/job-progress';
import { ProofResults } from '@/components/proof/results';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import { ErrorCard } from '@/components/ui/error-card';

export default function Proof() {
  const cache = useQueryClient();
  const latest = useLatestBacktest();
  const create = useCreateBacktest();
  const metadata = useMeta();
  const budget = usePlanningStore((state) => state.budget);
  const [accepted, setAccepted] = useState<JobAccepted>();
  const tracker = useJob(accepted);
  const report = useBacktest(
    tracker.data?.status === 'succeeded'
      ? (tracker.data.result_id ?? undefined)
      : undefined,
  );
  useEffect(() => {
    if (report.data) cache.setQueryData(operationsKeys.latest, report.data);
  }, [report.data, cache]);
  const run = () =>
    create.mutate(
      {
        budget: budget ?? metadata.data?.default_budget ?? 50_000_000,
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
      { onSuccess: setAccepted },
    );
  const data = report.data ?? latest.data;
  const decisionLead = data?.request.decision_lead_weeks;
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Prove / Show the difference"
        title="Proof"
        description="Simulated market — results until TBO data is connected"
        actions={
          <Button
            disabled={create.isPending || tracker.isRunning}
            onClick={run}
          >
            Run backtest
          </Button>
        }
      />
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
      {accepted && tracker.progress?.status === 'cancelled' && (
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
      <Card className="p-5">
        <h2 className="font-display text-xl font-bold">How we test</h2>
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
      </Card>
    </div>
  );
}
