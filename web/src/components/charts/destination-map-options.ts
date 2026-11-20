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
export function buildDestinationMapOption(
  heatmap: DemandHeatmap,
  colors: DemandColors,
  fitAll = false,
): ChartOption {
  const bubbles = destinationBubbles(heatmap);
  const max = Math.max(1, ...bubbles.map((b) => b.total));
  return {
    geo: {
      map: 'world-110m',
      roam: true,
      center: [80, 15],
      zoom: fitAll ? 1.3 : 2.5,
      scaleLimit: { min: 1, max: 12 },
      itemStyle: { areaColor: colors.land, borderColor: colors.border },
      emphasis: {
        itemStyle: { areaColor: colors.border },
        label: { show: false },
      },
    },
    visualMap: {
      type: 'continuous',
      dimension: 3,
      min: -0.45,
      max: 0.45,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      text: ['Higher YoY', 'Lower YoY'],
      inRange: { color: colors.diverging },
      calculable: true,
      formatter: (value) => formatPct(Number(value), 0),
    },
    tooltip: {
      trigger: 'item',
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const bubble = point ? bubbles[point.dataIndex] : undefined;
        return bubble
          ? `${bubble.name}\nHorizon P50: ${formatNumber(bubble.total)} units\nYoY: ${bubble.lift === null ? 'Unavailable' : formatPct(bubble.lift)}\nOpen offers: ${formatNumber(bubble.openOffers)}`
          : '';
      },
    },
    series: [
      {
        name: 'Destinations',
        type: 'scatter',
        coordinateSystem: 'geo',
        data: bubbles,
        symbolSize: (value: number[]) => 10 + 30 * Math.sqrt(value[2]! / max),
        itemStyle: {
          opacity: 0.85,
          borderColor: colors.border,
          borderWidth: 1,
        },
        emphasis: {
          label: { show: true, formatter: '{b}', color: colors.coral },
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
