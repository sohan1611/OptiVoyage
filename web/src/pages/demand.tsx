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
  hiddenDemand,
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
          })
        : {},
    [forecast.data, metadata.data, colors],
  );
  const item = forecast.data;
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
      <Card className="min-w-0">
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
                    height={410}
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
              height={410}
            />
          )}
        </CardContent>
      </Card>
      <div className="lg:hidden">
        <Sheet open={drawer} onOpenChange={setDrawer}>
          <SheetTrigger asChild>
            <Button variant="outline">Choose destination and product</Button>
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
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[250px_minmax(0,1fr)]">
        <Card className="hidden lg:block">
          <CardHeader>
            <CardTitle>Explore inventory</CardTitle>
          </CardHeader>
          <CardContent>{selector()}</CardContent>
        </Card>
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
          ) : item && !item.forecast.length ? (
            <EmptyState
              title="No forecast observations"
              description="Choose another product or forecast week to explore demand."
            />
          ) : forecast.error || metadata.error || !item || !metadata.data ? (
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
              <Card className="min-w-0">
                <CardHeader>
                  <CardTitle>{item.product.name}</CardTitle>
                  <p className="text-sm text-subtle">
                    Observed bookings, hidden demand and forecast uncertainty ·{' '}
                    {item.product.kind === 'hotel_room'
                      ? 'room-nights'
                      : 'seats'}
                  </p>
                  <label
                    className="mt-2 text-sm font-medium"
                    htmlFor="driver-week"
                  >
                    Inspect forecast week
                  </label>
                  <select
                    id="driver-week"
                    className="max-w-full rounded-md border bg-card p-2 text-sm"
                    value={item.driver_week}
                    onChange={(event) => selectWeek(event.target.value)}
                  >
                    {item.forecast.map((point) => (
                      <option key={point.stay_week} value={point.stay_week}>
                        {format(parseISO(point.stay_week), 'dd MMM yyyy')}
                      </option>
                    ))}
                  </select>
                </CardHeader>
                <CardContent>
                  <EChart
                    option={fanOption}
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
                    {formatNumber(item.history.length)} observed weeks. Horizon
                    P50{' '}
                    {formatNumber(
                      item.forecast.reduce((sum, p) => sum + p.q50, 0),
                    )}
                    . First week P05 {formatNumber(item.forecast[0]!.q05)}, P50{' '}
                    {formatNumber(item.forecast[0]!.q50)}, P95{' '}
                    {formatNumber(item.forecast[0]!.q95)}.
                  </p>
                </CardContent>
              </Card>
              <div
                role="note"
                aria-label="Hidden demand"
                className="rounded-xl border border-primary/30 bg-primary/5 p-5"
              >
                <p className="font-medium">
                  ≈ {formatNumber(hiddenDemand(item))}{' '}
                  {item.product.kind === 'hotel_room' ? 'room-nights' : 'seats'}{' '}
                  of demand were lost to sell-outs in the past year
                </p>
                <p className="mt-2 text-sm text-subtle">
                  Estimated unconstrained demand minus observed bookings over
                  the last 52 history weeks.
                </p>
              </div>
              <DemandProvenancePanels item={item} colors={colors} />
              <CapabilityNotice
                capability={explanations}
                feature="Explanations for items outside the precomputed set"
              />
              <DriversPanel item={item} />
            </>
          )}
        </div>
      </div>
    </div>
  );
}
