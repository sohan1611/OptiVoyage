import type { ItemForecast } from '@/api/types';
import type { LineSeriesOption } from 'echarts/charts';

const day = 86_400_000;
const week = 7 * day;
export const timestamp = (date: string) => Date.parse(date + 'T00:00:00Z');

export function stayWeekStart(date: string) {
  const time = timestamp(date);
  return time - ((new Date(time).getUTCDay() + 6) % 7) * day;
}

type Event = ItemForecast['events'][number];

const eventDetails = (event: Event) =>
  event.name +
  ' · ' +
  event.start_date +
  (event.end_date === event.start_date ? '' : ' to ' + event.end_date) +
  ' · ' +
  event.source;

/** Groups events in the same or consecutive stay weeks into a single chart band. */
export function eventAnnotations(events: Event[], color: string) {
  const clusters: {
    start: number;
    end: number;
    lastWeek: number;
    events: Event[];
  }[] = [];
  for (const event of [...events].sort((a, b) =>
    a.start_date.localeCompare(b.start_date),
  )) {
    const start = timestamp(event.start_date);
    const end = timestamp(event.end_date) + day;
    const lastWeek = stayWeekStart(event.end_date);
    const previous = clusters.at(-1);
    if (
      previous &&
      stayWeekStart(event.start_date) <= previous.lastWeek + week
    ) {
      previous.end = Math.max(previous.end, end);
      previous.lastWeek = Math.max(previous.lastWeek, lastWeek);
      previous.events.push(event);
    } else {
      clusters.push({ start, end, lastWeek, events: [event] });
    }
  }
  const bands = clusters.map((cluster) => ({
    ...cluster,
    details: cluster.events.map(eventDetails),
  }));
  const markers: LineSeriesOption['markArea'] = {
    label: { show: false },
    itemStyle: {
      color: 'transparent',
      borderColor: color,
      borderType: 'dotted',
      borderWidth: 1,
    },
    tooltip: { show: true, trigger: 'item', formatter: '{b}' },
    data: bands.map((band) => [
      { name: band.details.join('\n'), xAxis: band.start },
      { xAxis: band.end },
    ]),
  };
  return {
    markers,
    detailsAt: (stayWeek: string) => {
      const start = timestamp(stayWeek);
      return bands
        .filter((band) => band.start < start + week && band.end > start)
        .flatMap((band) => band.details);
    },
  };
}

/** Bounds chart percentiles around the reported median without changing the source data. */
export function displayQuantiles(low: number, median: number, high: number) {
  const middle = Math.max(0, median);
  return {
    q10: Math.max(0, Math.min(low, middle)),
    q50: middle,
    q90: Math.max(middle, high),
  };
}

/** Summarizes reconstructed minus observed demand across up to 52 completed stay weeks. */
export function estimatedUnmetDemand(item: ItemForecast) {
  const cutoff = stayWeekStart(item.as_of);
  const completed = item.series
    .filter((row) => timestamp(row.stay_week) < cutoff)
    .sort((a, b) => a.stay_week.localeCompare(b.stay_week));
  const lastWeek = completed.at(-1)?.stay_week;
  const lowerBound = lastWeek ? timestamp(lastWeek) - 51 * week : cutoff;
  const rows = completed.filter(
    (row) => timestamp(row.stay_week) >= lowerBound,
  );
  const firstWeek = rows[0]?.stay_week;
  const reconstructed = rows.flatMap((row) =>
    row.reconstructed_demand == null
      ? []
      : [row.reconstructed_demand - row.observed_net_bookings],
  );
  return {
    units: reconstructed.length
      ? reconstructed.reduce((sum, units) => sum + units, 0)
      : null,
    firstWeek,
    lastWeek,
    covered: reconstructed.length,
    weeks:
      firstWeek && lastWeek
        ? (timestamp(lastWeek) - timestamp(firstWeek)) / week + 1
        : 0,
  };
}
