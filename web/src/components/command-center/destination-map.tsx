import { EmptyState } from '@/components/ui/empty-state';
import { useMemo, useState, type ReactNode } from 'react';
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

export function DestinationMap({
  badge,
  footer,
}: {
  badge?: ReactNode;
  footer?: ReactNode;
} = {}) {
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
    <Card className="h-full min-w-0 rounded-[28px] border-transparent bg-canvas-strip shadow-none">
      <CardHeader className="p-6 pb-4 sm:p-7 sm:pb-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-xl">Destination Demand Map</CardTitle>
            <p className="mt-1 text-sm text-subtle">
              Horizon demand &amp; year-on-year lift across destinations
            </p>
          </div>
          <div className="flex items-center gap-2">
            {badge}
            <Button
              variant="outline"
              size="sm"
              className="rounded-full"
              onClick={() => setReset((value) => value + 1)}
            >
              Fit all
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="px-6 pb-6 sm:px-7 sm:pb-7">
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
              height={260}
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
        {footer}
      </CardContent>
    </Card>
  );
}
