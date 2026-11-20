import { EmptyState } from '@/components/ui/empty-state';
import { useMemo, useState } from 'react';
import { useDemandHeatmap } from '@/api/hooks';
import { useTheme } from '@/app/theme-context';
import { router } from '@/app/router';
import { EChart } from '@/components/charts/EChart';
import { useWorldMap } from '@/api/map-hooks';
import {
  buildDestinationMapOption,
  clickedDestination,
  destinationBubbles,
  destinationHref,
} from '@/components/charts/destination-map-options';
import { demandColors } from '@/components/charts/theme';
import { QueryState } from '@/components/demand/query-state';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { formatNumber, formatPct } from '@/lib/format';

export function DestinationMap() {
  const query = useDemandHeatmap();
  const map = useWorldMap(Boolean(query.data?.cells.length));
  const { resolvedTheme } = useTheme();
  const [reset, setReset] = useState(0);
  const option = useMemo(
    () =>
      query.data
        ? buildDestinationMapOption(
            query.data,
            demandColors(resolvedTheme),
            reset > 0,
          )
        : {},
    [query.data, resolvedTheme, reset],
  );
  const bubbles = query.data ? destinationBubbles(query.data) : [];
  return (
    <Card className="mb-6 min-w-0">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <CardTitle>Destination demand map</CardTitle>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setReset((value) => value + 1)}
          >
            Fit all
          </Button>
        </div>
        <p className="text-sm text-subtle">
          Bubble size shows horizon demand; blue to coral shows year-on-year
          lift. Select a destination to explore.
        </p>
      </CardHeader>
      <CardContent>
        {query.data && (!query.data.cells.length || !bubbles.length) ? (
          <EmptyState
            title="No destination demand"
            description="Load demand observations to explore destinations on the map."
          />
        ) : query.data && map.data ? (
          <>
            <EChart
              key={reset}
              option={option}
              height={360}
              ariaLabel="Destination demand map"
              summary={bubbles
                .map(
                  (bubble) =>
                    bubble.name +
                    ': ' +
                    formatNumber(bubble.total) +
                    ' horizon units, ' +
                    (bubble.lift === null
                      ? 'YoY unavailable'
                      : formatPct(bubble.lift) + ' YoY') +
                    '.',
                )
                .join(' ')}
              onEvents={{
                click: (params) => {
                  const id = clickedDestination(params);
                  if (id) void router.navigate({ href: destinationHref(id) });
                },
              }}
            />
            <ul
              className="sr-only focus-within:not-sr-only focus-within:space-y-2"
              aria-label="Destination demand summary"
            >
              {bubbles.map((bubble) => (
                <li key={bubble.destinationId}>
                  <a
                    className="rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    href={destinationHref(bubble.destinationId)}
                  >
                    {bubble.name}: {formatNumber(bubble.total)} horizon units,{' '}
                    {bubble.lift === null
                      ? 'YoY unavailable'
                      : `${formatPct(bubble.lift)} YoY`}
                    , {formatNumber(bubble.openOffers)} open offers
                  </a>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-subtle">
              Boundaries: world-atlas / Natural Earth, 110m. Demand combines
              room-nights and seats.
            </p>
          </>
        ) : (
          <QueryState
            error={query.error ?? map.error}
            retry={() => {
              void query.refetch();
              void map.refetch();
            }}
            label="destination map"
            height={388}
          />
        )}
      </CardContent>
    </Card>
  );
}
