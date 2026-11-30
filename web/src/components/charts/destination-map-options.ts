import type { DemandHeatmap } from '@/api/types';
import type { ChartOption } from './echarts';
import type { DemandColors } from './demand-options';
import { formatNumber, formatPct } from '@/lib/format';

/** Aggregates horizon demand and computes YoY lift against implied prior-year demand. */
export function destinationBubbles(heatmap: DemandHeatmap) {
  return heatmap.destinations.map((destination) => {
    const cells = heatmap.cells.filter(
      (c) => c.destination_id === destination.destination_id,
    );
    const total = cells.reduce((sum, c) => sum + c.p50, 0);
    const comparable = cells.filter((c) => c.yoy_lift !== null);
    const current = comparable.reduce((sum, c) => sum + c.p50, 0);
    const prior = comparable.reduce(
      (sum, c) => sum + c.p50 / (1 + c.yoy_lift!),
      0,
    );
    const lift = prior > 0 ? current / prior - 1 : null;
    return {
      name: destination.name,
      destinationId: destination.destination_id,
      total,
      lift,
      openOffers: destination.open_offer_count,
      value: [destination.lon, destination.lat, total, lift ?? 0],
    };
  });
}
const PADDING = 6;
const MIN_SPAN = { lon: 30, lat: 18 };

/** Geographic box around all destinations, padded, with a minimum span. */
export function destinationBounds(
  bubbles: ReturnType<typeof destinationBubbles>,
): [[number, number], [number, number]] | undefined {
  if (!bubbles.length) return undefined;
  const lons = bubbles.map((bubble) => bubble.value[0]!);
  const lats = bubbles.map((bubble) => bubble.value[1]!);
  let [west, east] = [Math.min(...lons) - PADDING, Math.max(...lons) + PADDING];
  let [south, north] = [
    Math.min(...lats) - PADDING,
    Math.max(...lats) + PADDING,
  ];
  if (east - west < MIN_SPAN.lon) {
    const middle = (east + west) / 2;
    [west, east] = [middle - MIN_SPAN.lon / 2, middle + MIN_SPAN.lon / 2];
  }
  if (north - south < MIN_SPAN.lat) {
    const middle = (north + south) / 2;
    [south, north] = [middle - MIN_SPAN.lat / 2, middle + MIN_SPAN.lat / 2];
  }
  return [
    [Math.max(-180, west), Math.min(85, north)],
    [Math.min(180, east), Math.max(-60, south)],
  ];
}

/** Map framed on the destinations; the YoY legend is rendered as HTML below the chart. */
export function buildDestinationMapOption(
  heatmap: DemandHeatmap,
  colors: DemandColors,
): ChartOption {
  const bubbles = destinationBubbles(heatmap);
  const max = Math.max(1, ...bubbles.map((b) => b.total));
  const [low, lowMid, , highMid, high] = colors.diverging;
  return {
    geo: {
      map: 'world-110m',
      roam: true,
      boundingCoords: destinationBounds(bubbles),
      top: 12,
      bottom: 12,
      left: 12,
      // Room for the right-hand destination labels.
      right: 56,
      scaleLimit: { min: 0.8, max: 12 },
      itemStyle: {
        areaColor: colors.sequential[0],
        borderColor: colors.border,
        borderWidth: 0.6,
      },
      emphasis: {
        itemStyle: { areaColor: colors.sequential[1] },
        label: { show: false },
      },
      select: { disabled: true },
    },
    visualMap: {
      type: 'continuous',
      dimension: 3,
      seriesIndex: 0,
      min: -0.45,
      max: 0.45,
      show: false,
      inRange: { color: [low, lowMid, highMid, high] },
    },
    tooltip: {
      trigger: 'item',
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const bubble = point ? bubbles[point.dataIndex] : undefined;
        return bubble
          ? `${bubble.name}
Horizon P50: ${formatNumber(bubble.total)} units
YoY: ${bubble.lift === null ? 'Unavailable' : formatPct(bubble.lift)}
Open offers: ${formatNumber(bubble.openOffers)}`
          : '';
      },
    },
    series: [
      {
        name: 'Destinations',
        type: 'scatter',
        coordinateSystem: 'geo',
        data: bubbles,
        symbolSize: (value: number[]) => 8 + 22 * Math.sqrt(value[2]! / max),
        itemStyle: {
          opacity: 0.9,
          borderColor: colors.muted,
          borderWidth: 1,
        },
        label: {
          show: true,
          formatter: '{b}',
          position: 'right',
          distance: 6,
          fontSize: 11,
          color: colors.muted,
          textBorderColor: colors.land,
          textBorderWidth: 3,
        },
        labelLayout: { hideOverlap: true },
        emphasis: {
          scale: 1.15,
          label: { color: colors.coral, fontWeight: 'bold' },
        },
      },
    ],
  };
}
export function clickedDestination(params: unknown): string | undefined {
  if (!params || typeof params !== 'object' || !('data' in params)) return;
  const data = params.data;
  return data &&
    typeof data === 'object' &&
    'destinationId' in data &&
    typeof data.destinationId === 'string'
    ? data.destinationId
    : undefined;
}
export function destinationHref(id: string): string {
  return `/app/demand?destination=${encodeURIComponent(id)}`;
}
