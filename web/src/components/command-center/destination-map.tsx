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
        ? buildDestinationMapOption(query.data, demandColors(resolvedTheme))
        : {},
    [query.data, resolvedTheme],
  );
  const bubbles = query.data ? destinationBubbles(query.data) : [];
  return (
    <Card className="h-full min-w-0 rounded-none border-0 bg-transparent shadow-none">
      <CardHeader className="px-0 pt-0 pb-4">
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
              onClick={() => setReset((value) => value + 1)}
            >
              Fit all
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="px-0 pb-0">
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
              height={380}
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
            <div className="mt-3 flex items-center justify-center gap-3 text-xs text-subtle">
              <span>Lower YoY (−45%)</span>
              <span
                aria-hidden="true"
                className="h-2 w-40 rounded-sm"
                style={{
                  background:
                    'linear-gradient(90deg, var(--chart-diverging-1), var(--chart-diverging-2), var(--chart-diverging-4), var(--chart-diverging-5))',
                }}
              />
              <span>Higher YoY (+45%)</span>
            </div>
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
