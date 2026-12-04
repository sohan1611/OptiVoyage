import { EventsTable } from '@/components/demand/events-table';
import { estimatedUnmetDemand } from '@/components/charts/demand-display';
import { useAssistantInventory } from '@/components/assistant/inventory-context';
import { EmptyState } from '@/components/ui/empty-state';
import '@/components/charts/demand-runtime';
import { useEffect, useMemo, useRef, useState } from 'react';
import { format, parseISO } from 'date-fns';
import {
  useDemandHeatmap,
  useItemForecast,
  useMeta,
  useProducts,
} from '@/api/hooks';
import { useDemandStore } from '@/api/demand-store';
import { useTheme } from '@/app/theme-context';
import { EChart } from '@/components/charts/EChart';
import {
  buildFanChartOption,
  buildHeatmapOption,
  clickedIndex,
  clickedWeek,
} from '@/components/charts/demand-options';
import { demandColors } from '@/components/charts/theme';
import { DemandSelector } from '@/components/demand/selector';
import { DemandProvenancePanels } from '@/components/demand/provenance-panels';
import { DriversPanel } from '@/components/demand/drivers-panel';
import { useCapability } from '@/api/capabilities';
import { CapabilityNotice } from '@/components/ui/capability-notice';

import { QueryState } from '@/components/demand/query-state';
import { GlossaryLabel } from '@/components/ui/glossary';
import { PageHeader } from '@/components/layout/page-header';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet';
import { formatNumber } from '@/lib/format';

export default function DemandExplorer() {
  const heatmap = useDemandHeatmap();
  const metadata = useMeta();
  const { resolvedTheme } = useTheme();
  const {
    destinationId,
    productId: selectedProductId,
    driverWeek,
    selectDestination,
    selectWeek,
  } = useDemandStore();
  const [requestedDestination] = useState(() =>
    new URLSearchParams(window.location.search).get('destination'),
  );
  const [drawer, setDrawer] = useState(false);
  const [showEvents, setShowEvents] = useState(true);
  const appliedDestination = useRef(false);
  useEffect(() => {
    if (
      !appliedDestination.current &&
      requestedDestination &&
      heatmap.data?.destinations.some(
        (d) => d.destination_id === requestedDestination,
      )
    ) {
      appliedDestination.current = true;
      selectDestination(requestedDestination);
    }
  }, [requestedDestination, heatmap.data, selectDestination]);
  const products = useProducts({ destination_id: destinationId });
  const productId =
    products.data?.items.find((p) => p.product_id === selectedProductId)
      ?.product_id ?? products.data?.items[0]?.product_id;
  const forecast = useItemForecast(productId, driverWeek);
  const explanations = useCapability('unbaked_explanations');
  const colors = useMemo(() => demandColors(resolvedTheme), [resolvedTheme]);
  const heatmapOption = useMemo(
    () => (heatmap.data ? buildHeatmapOption(heatmap.data, { colors }) : {}),
    [heatmap.data, colors],
  );
  const fanOption = useMemo(
    () =>
      forecast.data?.forecast.length && metadata.data
        ? buildFanChartOption(forecast.data, {
            colors,
            asOf: metadata.data.dataset.as_of,
            showEvents,
          })
        : {},
    [forecast.data, metadata.data, colors, showEvents],
  );
  const item = forecast.data;
  const unmet = item && estimatedUnmetDemand(item);
  useAssistantInventory(
    item?.product.product_id,
    item?.driver_week,
    item?.product.name,
  );
  const selector = (mobile = false) => (
    <DemandSelector
      destinations={heatmap.data?.destinations ?? []}
      products={products.data?.items}
      productId={productId}
      error={products.error}
      retry={() => void products.refetch()}
      layout={mobile ? 'stack' : 'row'}
      onProduct={mobile ? () => setDrawer(false) : undefined}
    />
  );
  return (
    <div className="min-w-0 space-y-6">
      <PageHeader
        eyebrow="Understand / Read the market"
        title="Demand Explorer"
        description="See when and where room-nights and flight seats are likely to sell."
      />
      <Card appearance="section" className="border-t-0 pt-0">
        <CardHeader>
          <CardTitle>Demand across the horizon</CardTitle>
          <p className="text-sm text-subtle">
            Weekly median demand · select a cell to explore its destination and
            drivers. Totals combine room-nights and seats.
          </p>
        </CardHeader>
        <CardContent>
          {heatmap.data && !heatmap.data.cells.length ? (
            <EmptyState
              title="No demand observations"
              description="Load inventory in the current horizon to explore destination demand."
            />
          ) : heatmap.data ? (
            <>
              <div className="overflow-x-auto">
                <div className="min-w-[640px]">
                  <EChart
                    option={heatmapOption}
                    // About 30 px per destination row keeps cells legible as the list grows.
                    height={Math.max(
                      220,
                      heatmap.data.destinations.length * 30 + 90,
                    )}
                    ariaLabel="Destination by travel week demand heatmap"
                    summary={
                      formatNumber(heatmap.data.destinations.length) +
                      ' destinations across ' +
                      formatNumber(heatmap.data.weeks.length) +
                      ' weeks. Total P50 demand ' +
                      formatNumber(
                        heatmap.data.cells.reduce(
                          (sum, cell) => sum + cell.p50,
                          0,
                        ),
                      ) +
                      ' units.'
                    }
                    onEvents={{
                      click: (params) => {
                        const index = clickedIndex(params);
                        const cell =
                          index === undefined
                            ? undefined
                            : heatmap.data.cells[index];
                        if (cell)
                          selectDestination(cell.destination_id, cell.week);
                      },
                    }}
                  />
                </div>
              </div>
              <p className="sr-only">
                {formatNumber(heatmap.data.destinations.length)} destinations
                across {formatNumber(heatmap.data.weeks.length)} weeks. Total
                <GlossaryLabel label="P50 demand" />{' '}
                {formatNumber(
                  heatmap.data.cells.reduce((sum, c) => sum + c.p50, 0),
                )}{' '}
                units.
              </p>
            </>
          ) : (
            <QueryState
              error={heatmap.error}
              retry={() => void heatmap.refetch()}
              label="heatmap"
              height={320}
            />
          )}
        </CardContent>
      </Card>
      <Card appearance="section">
        <CardHeader>
          <CardTitle>Explore inventory</CardTitle>
        </CardHeader>
        <CardContent className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(10rem,15rem)]">
          <div className="lg:hidden">
            <Sheet open={drawer} onOpenChange={setDrawer}>
              <SheetTrigger asChild>
                <Button variant="outline">
                  Choose destination and product
                </Button>
              </SheetTrigger>
              <SheetContent side="left">
                <SheetHeader>
                  <SheetTitle>Explore demand</SheetTitle>
                  <SheetDescription>
                    Select a destination and product.
                  </SheetDescription>
                </SheetHeader>
                <div className="px-6 pb-6">{selector(true)}</div>
              </SheetContent>
            </Sheet>
          </div>

          <div className="hidden min-w-0 lg:block">{selector()}</div>
          {item && item.forecast.length > 0 && (
            <div className="grid min-w-0 content-start gap-2">
              <label className="text-sm font-medium" htmlFor="driver-week">
                Inspect forecast week
              </label>
              <select
                id="driver-week"
                className="h-10 w-full rounded-md border border-input bg-linen px-2 text-sm"
                value={item.driver_week}
                onChange={(event) => selectWeek(event.target.value)}
              >
                {item.forecast.map((point) => (
                  <option key={point.stay_week} value={point.stay_week}>
                    {format(parseISO(point.stay_week), 'dd MMM yyyy')}
                  </option>
                ))}
              </select>
            </div>
          )}
        </CardContent>
      </Card>
      <div>
        <div className="min-w-0 space-y-6">
          {products.data && !products.data.items.length ? (
            <EmptyState
              title="No products in this destination"
              description="Choose another destination to explore demand forecasts."
            />
          ) : item && !item.forecast.length ? (
            <EmptyState
              title="No forecast observations"
              description="Choose another product or forecast week to explore demand."
            />
          ) : forecast.error ||
            metadata.error ||
            !item ||
            !unmet ||
            !metadata.data ? (
            <QueryState
              error={forecast.error ?? metadata.error}
              retry={() => {
                void forecast.refetch();
                void metadata.refetch();
              }}
              height={580}
              label="item forecast"
            />
          ) : (
            <>
              <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
                <Card appearance="section">
                  <CardHeader>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <CardTitle>{item.product.name}</CardTitle>
                      <label className="flex cursor-pointer items-center gap-2 text-sm text-subtle">
                        <input
                          className="size-4 accent-primary"
                          type="checkbox"
                          checked={showEvents}
                          onChange={(event) =>
                            setShowEvents(event.target.checked)
                          }
                        />
                        Show events
                      </label>
                    </div>
                    <p className="text-sm text-subtle">
                      Observed bookings, hidden demand and forecast uncertainty
                      ·{' '}
                      {item.product.kind === 'hotel_room'
                        ? 'room-nights'
                        : 'seats'}
                    </p>
                  </CardHeader>
                  <CardContent>
                    <EChart
                      option={fanOption}
                      describeTimeRange
                      tableSupplement={<EventsTable events={item.events} />}
                      height={400}
                      ariaLabel="Item bookings and demand forecast with uncertainty bands"
                      summary={
                        formatNumber(item.history.length) +
                        ' observed weeks. Horizon P50 ' +
                        formatNumber(
                          item.forecast.reduce(
                            (sum, point) => sum + point.q50,
                            0,
                          ),
                        ) +
                        ' demand units.'
                      }
                      onEvents={{
                        click: (params) => {
                          const week = clickedWeek(params);
                          if (
                            week &&
                            item.forecast.some(
                              (point) => point.stay_week === week,
                            )
                          )
                            selectWeek(week);
                        },
                      }}
                    />
                    <p className="sr-only">
                      {formatNumber(item.history.length)} observed weeks.
                      Horizon P50{' '}
                      {formatNumber(
                        item.forecast.reduce((sum, p) => sum + p.q50, 0),
                      )}
                      . First week P05 {formatNumber(item.forecast[0]!.q05)},
                      P50 {formatNumber(item.forecast[0]!.q50)}, P95{' '}
                      {formatNumber(item.forecast[0]!.q95)}.
                    </p>
                  </CardContent>
                </Card>
                <div className="min-w-0 space-y-4 lg:border-l lg:pl-5">
                  <CapabilityNotice
                    capability={explanations}
                    feature="Explanations for items outside the precomputed set"
                  />
                  <DriversPanel
                    item={item}
                    asOf={metadata.data.dataset.as_of}
                  />
                </div>
              </div>
              <div
                role="note"
                aria-label="Estimated unmet demand from sell-outs"
                className="rounded-md border bg-parchment p-4"
              >
                <p className="font-medium">
                  Estimated unmet demand from sell-outs:{' '}
                  {unmet.units === null ? (
                    'Not available'
                  ) : (
                    <>
                      ≈ {formatNumber(unmet.units)}{' '}
                      {item.product.kind === 'hotel_room'
                        ? 'room-nights'
                        : 'seats'}
                    </>
                  )}
                </p>
                <p className="mt-2 text-sm text-subtle">
                  Model estimate using reconstructed unconstrained demand minus
                  observed net bookings.
                  {unmet.firstWeek && unmet.lastWeek ? (
                    <>
                      {' '}
                      Stay weeks{' '}
                      <time dateTime={unmet.firstWeek}>
                        {unmet.firstWeek}
                      </time>{' '}
                      to <time dateTime={unmet.lastWeek}>{unmet.lastWeek}</time>
                      .
                    </>
                  ) : (
                    ' No completed stay weeks available.'
                  )}{' '}
                  Reconstruction available for {formatNumber(unmet.covered)} of{' '}
                  {formatNumber(unmet.weeks)} weeks.
                </p>
              </div>
              <DemandProvenancePanels
                item={item}
                colors={colors}
                showEvents={showEvents}
              />
            </>
          )}
        </div>
      </div>
    </div>
  );
}
