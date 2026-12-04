import { PlanMetadata } from '@/components/plan/plan-metadata';
import { useEffect } from 'react';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { useMissingPlan } from '@/api/planning-store';
import { usePlan } from '@/api/hooks';
import { PageHeader } from '@/components/layout/page-header';
import { comparePlans, comparisonCsv } from '@/components/plan/comparison';
import { ComparisonResults } from '@/components/plan/comparison-results';
import { PlanLibrary } from '@/components/plan/plan-library';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { QueryState } from '@/components/ui/query-state';
import { downloadCsv } from '@/lib/csv';
import {
  forgetPlan,
  planLabel,
  rememberPlan,
  usePlanLibrary,
} from '@/lib/plan-library';

export default function Compare() {
  const { a, b, plan: activePlan } = useSearch({ from: '/app/compare' });
  const navigate = useNavigate({ from: '/app/compare' });
  const entries = usePlanLibrary((state) => state.entries);
  const first = usePlan(a, true);
  const second = usePlan(b, true);
  const aMissing = useMissingPlan(a, first.error);
  const bMissing = useMissingPlan(b, second.error);
  useEffect(() => {
    if (!aMissing && !bMissing) return;
    void navigate({
      search: (search) => ({
        ...search,
        a: aMissing && search.a === a ? undefined : search.a,
        b: bMissing && search.b === b ? undefined : search.b,
      }),
      replace: true,
    });
  }, [a, b, aMissing, bMissing, navigate]);
  const aOpened = first.error ? undefined : first.data;
  const bOpened = second.error ? undefined : second.data;
  useEffect(() => {
    if (aOpened) rememberPlan(aOpened);
  }, [aOpened]);
  useEffect(() => {
    if (bOpened) rememberPlan(bOpened);
  }, [bOpened]);

  const selections = [
    { key: 'a', label: 'Plan A', id: aMissing ? undefined : a, query: first },
    { key: 'b', label: 'Plan B', id: bMissing ? undefined : b, query: second },
  ] as const;
  const comparison =
    a !== b &&
    first.data &&
    second.data &&
    !first.isFetching &&
    !second.isFetching &&
    !first.error &&
    !second.error
      ? comparePlans(
          first.data,
          second.data,
          entries.find((entry) => entry.id === a)?.dataset,
          entries.find((entry) => entry.id === b)?.dataset,
        )
      : undefined;
  const remove = (id: string) => {
    forgetPlan(id);
    if (id === a || id === b)
      void navigate({
        search: (search) => ({
          ...search,
          a: search.a === id ? undefined : search.a,
          b: search.b === id ? undefined : search.b,
        }),
        replace: true,
      });
  };

  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Plan / Compare scenarios"
        title="Compare plans"
        metadata={selections.map(
          ({ key, id, query, label }) =>
            id && (
              <PlanMetadata
                key={key}
                id={id}
                plan={query.error ? undefined : query.data}
                active={id === activePlan}
                context={label + ' context'}
              />
            ),
        )}
        description="Compare request settings, expected results and buy lines side by side."
        actions={
          comparison && (
            <Button
              variant="outline"
              onClick={() =>
                downloadCsv(
                  'optivoyage-comparison.csv',
                  comparisonCsv(comparison),
                )
              }
            >
              Download comparison (CSV)
            </Button>
          )
        }
      />
      <Card appearance="section" className="grid gap-4 sm:grid-cols-2">
        {selections.map(({ key, label, id, query }) => (
          <div className="min-w-0 space-y-2" key={key}>
            <label className="grid min-w-0 gap-2 text-sm font-medium">
              {label}
              <select
                className="h-10 min-w-0 rounded-md border bg-card px-3 focus-visible:outline-2 focus-visible:outline-ring"
                value={id ?? ''}
                onChange={(event) => {
                  const value = event.target.value || undefined;
                  void navigate({
                    search: (search) => ({ ...search, [key]: value }),
                  });
                }}
              >
                <option value="">Choose a plan</option>
                {id && !entries.some((entry) => entry.id === id) && (
                  <option value={id}>
                    {planLabel(id, undefined, query.data)}
                  </option>
                )}
                {entries.map((entry) => (
                  <option key={entry.id} value={entry.id}>
                    {planLabel(
                      entry.id,
                      entry,
                      id === entry.id ? query.data : undefined,
                    )}
                    {entry.id === activePlan ? ' · Active' : ''}
                  </option>
                ))}
              </select>
            </label>
            {id &&
              (query.error || !query.data ? (
                <QueryState
                  label={label}
                  error={query.error}
                  retry={() => void query.refetch()}
                  height={72}
                />
              ) : (
                <Link
                  to="/app/command-center"
                  search={{ plan: id }}
                  className="inline-block text-sm text-info underline underline-offset-4"
                >
                  Open {label}
                </Link>
              ))}
          </div>
        ))}
        {!a || !b ? (
          <p className="text-sm text-subtle sm:col-span-2">
            Choose two saved plans or open a comparison link.
          </p>
        ) : a === b ? (
          <p role="status" className="text-sm text-subtle sm:col-span-2">
            Choose a different plan for each side.
          </p>
        ) : null}
      </Card>
      {comparison && <ComparisonResults comparison={comparison} />}
      <PlanLibrary entries={entries} remove={remove} compareWith={b} />
    </div>
  );
}
