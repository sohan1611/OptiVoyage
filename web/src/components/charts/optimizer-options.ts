import type { Frontier, PlanResponse } from '@/api/types';
import { solverLabel } from '@/lib/solver';
import {
  formatINR,
  formatINRWithExact,
  formatNumber,
  formatPct,
} from '@/lib/format';
import type { ChartOption } from './echarts';

export type OptimizerColors = {
  coral: string;
  blue: string;
  muted: string;
  land: string;
  border: string;
  diverging: string[];
};
type AllocationNode = {
  name: string;
  value: [number, number];
  children?: AllocationNode[];
};

/** Aggregates spend in INR and spend-weighted ROI by destination, then product. */
export function buildTreemapOption(
  plan: PlanResponse,
  colors: OptimizerColors,
): ChartOption {
  const destinations = new Map<
    string,
    {
      name: string;
      products: Map<string, { name: string; spend: number; profit: number }>;
    }
  >();
  for (const line of plan.lines) {
    const destination = destinations.get(line.destination_id) ?? {
      name: line.destination_name,
      products: new Map<
        string,
        { name: string; spend: number; profit: number }
      >(),
    };
    const product = destination.products.get(line.product_id) ?? {
      name: line.product_name,
      spend: 0,
      profit: 0,
    };
    product.spend += line.spend;
    product.profit += line.expected_profit;
    destination.products.set(line.product_id, product);
    destinations.set(line.destination_id, destination);
  }
  const data: AllocationNode[] = [...destinations.values()].map(
    ({ name, products }) => {
      const values = [...products.values()];
      const spend = values.reduce((sum, product) => sum + product.spend, 0);
      const profit = values.reduce((sum, product) => sum + product.profit, 0);
      return {
        name,
        value: [spend, spend ? profit / spend : 0],
        children: values.map((product) => ({
          name: product.name,
          value: [
            product.spend,
            product.spend ? product.profit / product.spend : 0,
          ],
        })),
      };
    },
  );
  return {
    tooltip: {
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const value = point?.value;
        return Array.isArray(value)
          ? (point?.name ?? '') +
              '\nSpend ' +
              formatINRWithExact(Number(value[0])) +
              '\nExpected ROI ' +
              formatPct(Number(value[1]))
          : '';
      },
    },
    series: [
      {
        name: 'Allocation',
        type: 'treemap',
        data,
        width: '100%',
        height: '88%',
        top: 0,
        roam: false,
        nodeClick: false,
        breadcrumb: { show: false },
        visualDimension: 1,
        visualMin: -0.1,
        visualMax: 0.4,
        color: colors.diverging,
        colorMappingBy: 'value',
        label: { show: true, overflow: 'truncate' },
        upperLabel: { show: true, height: 28 },
        levels: [
          {
            itemStyle: {
              borderColor: colors.border,
              borderWidth: 2,
              gapWidth: 3,
            },
          },
          {
            itemStyle: {
              borderColor: colors.land,
              borderWidth: 2,
              gapWidth: 2,
            },
            upperLabel: { show: true },
          },
          {
            color: colors.diverging,
            colorMappingBy: 'value',
            visualMin: -0.1,
            visualMax: 0.4,
          },
        ],
      },
    ],
  };
}

/** Conserves the maximum INR budget through product kinds, destinations and an unallocated balance. */
export function buildSankeyOption(plan: PlanResponse): ChartOption {
  const kinds = new Map<string, number>();
  const destinations = new Set<string>();
  const flows = new Map<
    string,
    { source: string; target: string; value: number }
  >();
  for (const line of plan.lines) {
    const kind = line.kind === 'hotel_room' ? 'Hotel rooms' : 'Flight blocks';
    kinds.set(kind, (kinds.get(kind) ?? 0) + line.spend);
    destinations.add(line.destination_name);
    const key = kind + ':' + line.destination_id;
    const flow = flows.get(key) ?? {
      source: kind,
      target: line.destination_name,
      value: 0,
    };
    flow.value += line.spend;
    flows.set(key, flow);
  }
  const spent = [...kinds.values()].reduce((sum, value) => sum + value, 0);
  const remainder = Math.max(0, plan.metrics.budget - spent);
  return {
    tooltip: {
      renderMode: 'richText',
      valueFormatter: (value) =>
        value == null ? '—' : formatINRWithExact(Number(value)),
    },
    series: [
      {
        name: 'Budget flow',
        type: 'sankey',
        left: 5,
        right: 85,
        top: 12,
        bottom: 12,
        nodeWidth: 12,
        nodeGap: 12,
        draggable: false,
        emphasis: { focus: 'adjacency' },
        lineStyle: { color: 'source', opacity: 0.3, curveness: 0.5 },
        data: [
          'Budget',
          ...kinds.keys(),
          ...destinations,
          ...(remainder ? ['Unallocated'] : []),
        ].map((name) => ({ name })),
        links: [
          ...[...kinds].map(([target, value]) => ({
            source: 'Budget',
            target,
            value,
          })),
          ...flows.values(),
          ...(remainder
            ? [{ source: 'Budget', target: 'Unallocated', value: remainder }]
            : []),
        ],
      },
    ],
  };
}

/** Plots CVaR and profit in INR, highlighting the supplied knee and the current lambda (interpolated between samples). */
export function buildFrontierOption(
  frontier: Frontier,
  lambda: number,
  colors: OptimizerColors,
): ChartOption {
  const sorted = [...frontier.points].sort(
    (a, b) => a.risk_aversion - b.risk_aversion,
  );
  const lower =
    sorted.filter((point) => point.risk_aversion <= lambda).at(-1) ?? sorted[0];
  const upper =
    sorted.find((point) => point.risk_aversion >= lambda) ?? sorted.at(-1);
  const fraction =
    lower && upper && upper.risk_aversion !== lower.risk_aversion
      ? (lambda - lower.risk_aversion) /
        (upper.risk_aversion - lower.risk_aversion)
      : 0;
  const current =
    lower && upper
      ? [
          lower.cvar_95 + (upper.cvar_95 - lower.cvar_95) * fraction,
          lower.expected_profit +
            (upper.expected_profit - lower.expected_profit) * fraction,
          lambda,
        ]
      : undefined;
  const knee = frontier.points[frontier.knee_index];
  return {
    grid: { left: 8, right: 20, top: 60, bottom: 55, containLabel: true },
    legend: { type: 'scroll', top: 0 },
    tooltip: {
      trigger: 'item',
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const value = point?.value;
        return Array.isArray(value)
          ? (point?.seriesName ?? '') +
              '\nWorst 5% average loss ' +
              formatINRWithExact(Number(value[0])) +
              '\nExpected profit ' +
              formatINRWithExact(Number(value[1])) +
              '\nλ ' +
              formatNumber(Number(value[2]), 2) +
              frontierSolverText(frontier, value)
          : '';
      },
    },
    xAxis: {
      type: 'value',
      name: 'CVaR₉₅ loss (₹)',
      nameLocation: 'middle',
      nameGap: 35,
      scale: true,
      axisLabel: { formatter: (value: number) => formatINR(value) },
    },
    yAxis: {
      type: 'value',
      name: 'Expected profit (₹)',
      scale: true,
      axisLabel: { formatter: (value: number) => formatINR(value) },
    },
    series: [
      {
        name: 'Efficient frontier',
        type: 'line',
        smooth: false,
        itemStyle: { color: colors.blue },
        data: [...frontier.points]
          .sort((a, b) => a.cvar_95 - b.cvar_95)
          .map((point) => [
            point.cvar_95,
            point.expected_profit,
            point.risk_aversion,
          ]),
      },
      {
        name: 'Recommended knee',
        type: 'scatter',
        symbol: 'diamond',
        symbolSize: 18,
        itemStyle: { color: colors.coral },
        data: knee
          ? [[knee.cvar_95, knee.expected_profit, knee.risk_aversion]]
          : [],
      },
      {
        name: 'Current λ',
        type: 'scatter',
        symbol: 'circle',
        symbolSize: 22,
        itemStyle: { color: colors.muted, opacity: 0.7 },
        data: current ? [current] : [],
      },
    ],
  };
}

/** Finds the frontier point behind a chart value and describes how it was solved. */
function frontierSolverText(frontier: Frontier, value: readonly unknown[]) {
  const point = frontier.points.find(
    (candidate) =>
      candidate.risk_aversion === Number(value[2]) &&
      candidate.expected_profit === Number(value[1]),
  );
  return point ? '\n' + solverLabel(point.solver) : '';
}
