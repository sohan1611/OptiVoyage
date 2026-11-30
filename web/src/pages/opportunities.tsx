import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { SkeletonGrid } from '@/components/ui/skeleton-grid';
import { EmptyState } from '@/components/ui/empty-state';
import { useMemo, useState } from 'react';
import type { SortingState } from '@tanstack/react-table';
import { Link } from '@tanstack/react-router';
import { useDestinations, useMeta, useOpportunities } from '@/api/hooks';
import { QueryState } from '@/components/demand/query-state';
import { PageHeader } from '@/components/layout/page-header';
import {
  OpportunityFilters,
  type KindFilter,
} from '@/components/opportunities/filters';
import { OpportunitiesTable } from '@/components/opportunities/opportunities-table';
import { OpportunitySummary } from '@/components/opportunities/summary';
import { Button } from '@/components/ui/button';
import { formatNumber } from '@/lib/format';

const pageSize = 500;
const defaultSort: SortingState = [{ id: 'score', desc: true }];
export default function Opportunities() {
  const planWrite = usePermission('plan:write');
  const [destination, setDestination] = useState('');
  const [kind, setKind] = useState<KindFilter>('all');
  const [minScore, setMinScore] = useState(0);
  const [offset, setOffset] = useState(0);
  const [sorting, setSorting] = useState(defaultSort);
  const [shortlist, setShortlist] = useState<string[]>([]);
  const toggleOffer = (offerId: string) =>
    setShortlist((previous) =>
      previous.includes(offerId)
        ? previous.filter((id) => id !== offerId)
        : [...previous, offerId],
    );
  const destinations = useDestinations();
  const metadata = useMeta();
  const query = useOpportunities({
    limit: pageSize,
    offset,
    ...(destination ? { destination_id: destination } : {}),
    ...(kind === 'all' ? {} : { kind }),
  });
  const items = useMemo(
    () => query.data?.items.filter((item) => item.score >= minScore) ?? [],
    [query.data, minScore],
  );
  const reset = () => {
    setDestination('');
    setKind('all');
    setMinScore(0);
    setSorting(defaultSort);
    setOffset(0);
  };
  return (
    <div className="min-w-0 space-y-6">
      <PageHeader
        eyebrow="Plan / Find the edge"
        title="Opportunities"
        description="Find hotel and flight inventory worth pre-buying before the market catches up."
      />
      {destinations.error ? (
        <QueryState
          error={destinations.error}
          retry={() => void destinations.refetch()}
          label="destinations"
        />
      ) : (
        <OpportunityFilters
          destinations={destinations.data?.items ?? []}
          destination={destination}
          kind={kind}
          minScore={minScore}
          onDestination={(value) => {
            setDestination(value);
            setOffset(0);
          }}
          onKind={(value) => {
            setKind(value);
            setOffset(0);
          }}
          onScore={setMinScore}
          sorting={sorting}
          onSort={setSorting}
          onReset={reset}
        />
      )}
      {query.error || !query.data ? (
        <QueryState
          error={query.error}
          retry={() => void query.refetch()}
          label="opportunities"
        >
          <div className="space-y-6">
            <SkeletonGrid
              count={3}
              className="grid gap-4 sm:grid-cols-3"
              heightClass="h-32"
            />
            <SkeletonGrid count={1} className="grid" heightClass="h-[660px]" />
          </div>
        </QueryState>
      ) : (
        <>
          <OpportunitySummary items={items} shortlisted={shortlist.length} />
          <div>
            <h2 className="text-lg font-semibold tracking-tight">
              Ranked opportunities
            </h2>
            <p className="mt-1 text-sm text-subtle">
              Ranked by opportunity score. Select an item for details.
              {query.data.total > pageSize &&
                ' Summary, minimum score and sorting apply to the current page.'}
            </p>
          </div>
          {items.length ? (
            <OpportunitiesTable
              key={destination + kind + offset}
              items={items}
              sorting={sorting}
              onSortingChange={setSorting}
              offset={offset}
              shortlist={shortlist}
              onToggleOffer={toggleOffer}
              asOf={metadata.data?.dataset.as_of}
            />
          ) : (
            <EmptyState
              title="No opportunities match"
              description="Try another destination, inventory kind or lower minimum score."
            >
              <Button variant="outline" className="mt-4" onClick={reset}>
                Clear filters
              </Button>
            </EmptyState>
          )}
          {(query.data.total > pageSize || offset > 0) && (
            <nav
              aria-label="Opportunity pages"
              className="flex flex-wrap items-center justify-between gap-3"
            >
              <p className="text-sm text-subtle">
                Page {formatNumber(Math.floor(offset / pageSize) + 1)} ·{' '}
                {formatNumber(query.data.total)} candidates before minimum score
              </p>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - pageSize))}
                >
                  Previous page
                </Button>
                <Button
                  variant="outline"
                  disabled={
                    offset + query.data.items.length >= query.data.total
                  }
                  onClick={() => setOffset(offset + pageSize)}
                >
                  Next page
                </Button>
              </div>
            </nav>
          )}
        </>
      )}
      {shortlist.length > 0 && (
        <div className="sticky bottom-3 z-20 flex flex-wrap items-center justify-between gap-2 rounded-md border bg-parchment p-3 shadow-soft">
          <p className="mr-auto text-sm font-semibold" role="status">
            {formatNumber(shortlist.length)}{' '}
            {shortlist.length === 1 ? 'offer' : 'offers'} selected
          </p>
          <Button variant="outline" onClick={() => setShortlist([])}>
            Clear selection
          </Button>
          {planWrite.allowed ? (
            <Button asChild>
              <Link
                to="/app/optimizer"
                search={{ include_offer_ids: shortlist }}
              >
                Optimize with {formatNumber(shortlist.length)} selected
              </Link>
            </Button>
          ) : (
            <PermissionNotice reason={planWrite.reason} />
          )}
        </div>
      )}
    </div>
  );
}
