import { PlanMetadata } from '@/components/plan/plan-metadata';
import { format, parseISO } from 'date-fns';
import { Link, useNavigate } from '@tanstack/react-router';
import { useSelectedPlan, useSelectedPlanRecovery } from '@/api/planning-store';
import { usePlanFinancials } from '@/api/procurement-hooks';
import { FinancialsReport } from '@/components/financials/financials-report';
import { PageHeader } from '@/components/layout/page-header';
import { SavedPlanSelect } from '@/components/plan/saved-plan-select';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';

export default function Financials() {
  const navigate = useNavigate({ from: '/app/financials' });
  const selected = useSelectedPlan();
  const id = selected.missing ? undefined : selected.id;
  const verified =
    selected.query.data && !selected.query.error ? id : undefined;
  const query = usePlanFinancials(verified);
  const recovering = useSelectedPlanRecovery(verified, query.error);
  const data = recovering || selected.missing ? undefined : query.data;
  const error =
    recovering || selected.missing
      ? null
      : (selected.query.error ?? query.error);

  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Execute / Review capital"
        title="Plan financials"
        metadata={
          <PlanMetadata id={id} plan={id ? selected.query.data : undefined} />
        }
        description="Review committed capital, expected profit and when cash enters or leaves the plan."
        actions={
          data && (
            <p className="text-sm text-subtle">
              <time dateTime={data.as_of}>
                As of {format(parseISO(data.as_of), 'dd MMM yyyy')}
              </time>{' '}
              · INR
            </p>
          )
        }
      />
      <div className="sm:max-w-sm">
        <SavedPlanSelect
          value={recovering ? undefined : id}
          emptyLabel="Choose a saved plan"
          onChange={(plan) =>
            void navigate({ search: (previous) => ({ ...previous, plan }) })
          }
        />
      </div>
      {!id && !selected.missing ? (
        <EmptyState
          title="Select a plan to review financials"
          description="Choose a saved plan or build one in Command Center."
        >
          <Link
            to="/app/command-center"
            className="mt-3 inline-block text-sm font-medium text-info underline underline-offset-4"
          >
            Open Command Center
          </Link>
        </EmptyState>
      ) : error || !data ? (
        <QueryState
          error={error}
          label="plan financials"
          retry={() => {
            if (verified) void query.refetch();
            else if (id) void selected.query.refetch();
          }}
        />
      ) : (
        <FinancialsReport financials={data} />
      )}
    </div>
  );
}
