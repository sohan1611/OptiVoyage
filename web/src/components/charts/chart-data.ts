import type { ChartOption } from './echarts';
import { formatINRWithExact, formatNumber, formatPct } from '@/lib/format';

type Unit = 'INR' | '%' | 'units' | 'scenarios' | 'weeks' | '';
type Datum = { value: number | string | null; unit?: Unit };
type Axis = { name: string; type: string; categories: string[] };
export type ChartData = { headings: string[]; rows: Datum[][] };

function object(value: unknown): Record<string, unknown> {
  return value != null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

const list = (value: unknown): unknown[] =>
  Array.isArray(value) ? value : value == null ? [] : [value];
const text = (value: unknown) => (typeof value === 'string' ? value : '');
const cell = (value: unknown, unit?: Unit): Datum => ({
  value:
    typeof value === 'string' ||
    (typeof value === 'number' && Number.isFinite(value))
      ? value
      : null,
  unit,
});

function axes(value: unknown): Axis[] {
  return list(value).map((entry) => {
    const axis = object(entry);
    return {
      name: text(axis.name),
      type: text(axis.type),
      categories: list(axis.data).map((entry) =>
        String(object(entry).value ?? entry),
      ),
    };
  });
}

function axisUnit(axis?: Axis): Unit {
  const label = axis?.name ?? '';
  if (/₹|\bINR\b/i.test(label)) return 'INR';
  if (/%|quantile|coverage|WAPE|probability|availability/i.test(label))
    return '%';
  if (/scenario/i.test(label)) return 'scenarios';
  if (/week/i.test(label)) return 'weeks';
  if (/unit|booking|demand/i.test(label)) return 'units';
  return '';
}

function seriesUnit(
  series: Record<string, unknown>,
  x: Axis[],
  y: Axis[],
): Unit {
  const horizontal = y[0]?.type === 'category';
  const index = horizontal ? series.xAxisIndex : series.yAxisIndex;
  return axisUnit((horizontal ? x : y)[typeof index === 'number' ? index : 0]);
}

export function legendWithUnits(option: ChartOption): ChartOption['legend'] {
  if (!option.legend) return undefined;
  const series = list(option.series).map(object);
  const x = axes(option.xAxis);
  const y = axes(option.yAxis);
  const formatter = (name: string) => {
    const item = series.find((entry) => entry.name === name);
    const unit = item ? seriesUnit(item, x, y) : '';
    return unit ? `${name} (${unit})` : name;
  };
  if (Array.isArray(option.legend))
    return option.legend.map((legend) => ({
      ...legend,
      formatter: legend.formatter ?? formatter,
    }));
  return { ...option.legend, formatter: option.legend.formatter ?? formatter };
}

export function chartData(option: ChartOption): ChartData {
  const series = list(option.series).map(object);
  const x = axes(option.xAxis);
  const y = axes(option.yAxis);
  const first = series[0];
  if (first?.type === 'sankey')
    return {
      headings: ['From', 'To', 'Flow (INR)'],
      rows: list(first.links).map((entry) => {
        const link = object(entry);
        return [cell(link.source), cell(link.target), cell(link.value, 'INR')];
      }),
    };
  if (first?.type === 'treemap') {
    const rows: Datum[][] = [];
    const append = (entries: unknown, parent = '') => {
      for (const entry of list(entries)) {
        const item = object(entry);
        const label = parent + text(item.name);
        const [spend, roi] = list(item.value);
        rows.push([cell(label), cell(spend, 'INR'), cell(roi, '%')]);
        append(item.children, label + ' › ');
      }
    };
    append(first.data);
    return {
      headings: ['Allocation', 'Spend (INR)', 'Expected ROI (%)'],
      rows,
    };
  }
  if (first?.coordinateSystem === 'geo')
    return {
      headings: [
        'Destination',
        'Longitude',
        'Latitude',
        'Median demand (units)',
        'Year-over-year lift (%)',
        'Open offers',
      ],
      rows: list(first.data).map((entry) => {
        const item = object(entry);
        const [lon, lat, demand, lift] = list(item.value);
        return [
          cell(item.name),
          cell(lon),
          cell(lat),
          cell(demand, 'units'),
          cell(item.lift === null ? null : lift, '%'),
          cell(item.openOffers),
        ];
      }),
    };
  if (first?.type === 'custom')
    return {
      headings: ['Profit from (INR)', 'Profit to (INR)', 'Scenarios'],
      rows: list(first.data).map((entry) => {
        const [lower, upper, count] = list(entry);
        return [
          cell(lower, 'INR'),
          cell(upper, 'INR'),
          cell(count, 'scenarios'),
        ];
      }),
    };
  if (first?.type === 'heatmap') {
    const destinations = y[0]?.categories ?? [];
    const weeks = x[0]?.categories ?? [];
    const data = new Map(
      list(first.data).map((entry) => {
        const [week, destination, value] = list(entry);
        return [String(week) + ':' + String(destination), value];
      }),
    );
    return {
      headings: [
        'Travel week',
        ...destinations.map((name) => name + ' (units)'),
      ],
      rows: data.size
        ? weeks.map((week, index) => [
            cell(week),
            ...destinations.map((_, destination) =>
              cell(data.get(index + ':' + destination), 'units'),
            ),
          ])
        : [],
    };
  }
  const horizontal = y[0]?.type === 'category';
  const axis = horizontal ? y[0] : x[0];
  const groups = new Map<string, { category: Datum; values: Datum[] }>();
  const visible = series.filter(
    (entry) => !/\bbase$|^Tolerance lower$/.test(text(entry.name)),
  );
  for (const [column, item] of visible.entries()) {
    const base =
      item.stack == null
        ? undefined
        : series.find((entry) => entry.stack === item.stack && entry !== item);
    const baseValues = list(base?.data);
    const unit = seriesUnit(item, x, y);
    for (const [index, raw] of list(item.data).entries()) {
      const point = object(raw);
      const value = point.value ?? raw;
      const tuple = Array.isArray(value) ? (value as unknown[]) : undefined;
      let category =
        tuple?.[0] ?? axis?.categories[index] ?? point.name ?? index + 1;
      if (axis?.type === 'category' && typeof category === 'number')
        category = axis.categories[category] ?? category;
      if (
        axis?.type === 'time' &&
        typeof category === 'number' &&
        Number.isFinite(category)
      )
        category = new Date(category).toISOString().slice(0, 10);
      const categoryUnit =
        axis?.type === 'category' || axis?.type === 'time'
          ? ''
          : axisUnit(axis);
      const categoryValue = cell(category, categoryUnit).value ?? index + 1;
      const namedPoint =
        typeof point.name === 'string' && tuple && axis?.type === 'value';
      const key = namedPoint
        ? `${text(point.name)}:${categoryValue}`
        : String(categoryValue);
      let row = groups.get(key);
      if (!row) {
        const label =
          typeof point.name === 'string' && tuple && axis?.type === 'value'
            ? `${point.name} · ${formatChartDatum(cell(category, categoryUnit))}`
            : category;
        row = {
          category: cell(label, categoryUnit),
          values: visible.map(() => cell(null)),
        };
        groups.set(key, row);
      }
      let amount = tuple ? tuple[1] : value;
      const lower = list(baseValues[index])[1];
      if (typeof amount === 'number' && typeof lower === 'number')
        amount = `${formatChartDatum(cell(lower, unit))}–${formatChartDatum(cell(lower + amount, unit))}`;
      const datum = cell(amount, unit);
      const note = text(point.tableNote);
      row.values[column] = note
        ? cell(formatChartDatum(datum) + ' · ' + note)
        : datum;
    }
  }
  return {
    headings: [
      axis?.name || (axis?.type === 'time' ? 'Week' : 'Category'),
      ...visible.map((item, index) => {
        const unit = seriesUnit(item, x, y);
        return (
          (text(item.name) || `Series ${formatNumber(index + 1)}`) +
          (unit ? ` (${unit})` : '')
        );
      }),
    ],
    rows: [...groups.values()].map(({ category, values }) => [
      category,
      ...values,
    ]),
  };
}

export function formatChartDatum({ value, unit }: Datum) {
  if (value == null) return '—';
  if (typeof value === 'string') return value;
  if (unit === 'INR') return formatINRWithExact(value);
  if (unit === '%') return formatPct(value);
  return formatNumber(value, Number.isInteger(value) ? 0 : 2);
}
