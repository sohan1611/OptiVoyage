import './analysis-runtime';
import type {
  PlanResponse,
  PricingCurve,
  RiskReport,
  TimingAnalysis,
} from '@/api/types';
import type { ChartOption } from './echarts';
import type { demandColors } from './theme';
import {
  formatINR,
  formatINRWithExact,
  formatNumber,
  formatPct,
} from '@/lib/format';

type Colors = ReturnType<typeof demandColors>;
const moneyAxis = (value: number) => formatINR(value);

/** Places loss thresholds at negative P&L coordinates in INR; the shaded worst 5% tail ends at negative VaR. */
export function buildRiskDistributionOption(
  report: RiskReport,
  colors: Colors,
): ChartOption {
  const lower = Math.min(
    -report.var_95,
    ...report.histogram.map((bin) => bin.lo),
  );
  return {
    grid: { left: 30, right: 24, top: 40, bottom: 48, containLabel: true },
    tooltip: {
      renderMode: 'richText',
      formatter: (params) => {
        const point = Array.isArray(params) ? params[0] : params;
        const value = point?.value;
        return Array.isArray(value)
          ? `${formatINRWithExact(Number(value[0]))} to ${formatINRWithExact(Number(value[1]))}\n${formatNumber(Number(value[2]))} scenarios`
          : '';
      },
    },
    xAxis: {
      type: 'value',
      name: 'Scenario P&L (₹)',
      nameLocation: 'middle',
      nameGap: 32,
      axisLabel: { formatter: moneyAxis },
    },
    // A vertical axis title keeps the space above the plot free for the CVaR label.
    yAxis: {
      type: 'value',
      name: 'Scenarios',
      nameLocation: 'middle',
      nameRotate: 90,
      nameGap: 44,
      axisLabel: { formatter: (value: number) => formatNumber(value) },
    },
    series: [
      {
        type: 'custom',
        name: 'P&L distribution',
        dimensions: ['From', 'To', 'Scenarios'],
        encode: { x: [0, 1], y: 2 },
        data: report.histogram.map((bin) => [bin.lo, bin.hi, bin.count]),
        renderItem: (_params, api) => {
          const lo = Number(api.value(0));
          const hi = Number(api.value(1));
          const start = api.coord([lo, 0]);
          const end = api.coord([hi, Number(api.value(2))]);
          return {
            type: 'rect',
            shape: {
              x: start[0]!,
              y: end[1]!,
              width: Math.max(0, end[0]! - start[0]! - 1),
              height: Math.max(0, start[1]! - end[1]!),
            },
            style: {
              fill: hi <= -report.var_95 ? colors.red : colors.blue,
              opacity: 0.8,
            },
          };
        },
        markLine: {
          symbol: 'none',
          data: [
            {
              name: 'VaR₉₅',
              xAxis: -report.var_95,
              lineStyle: { color: colors.red },
              label: {
                formatter: `VaR₉₅ loss ${formatINRWithExact(report.var_95)}`,
                position: 'insideEndTop',
              },
            },
            {
              name: 'Expected profit',
              xAxis: report.expected_profit,
              lineStyle: { color: colors.coral },
              label: { formatter: 'Expected profit', position: 'insideEndTop' },
            },
          ],
        },
        markArea: {
          silent: true,
          itemStyle: { color: colors.red, opacity: 0.16 },
          // Above the plot, starting at the tail and running right, so it never clips or overlaps.
          label: { position: 'top', align: 'left', distance: 8, fontSize: 11 },
          data: [
            [
              {
                name: `CVaR₉₅ · Worst 5% average loss ${formatINRWithExact(report.cvar_95)}`,
                xAxis: lower,
              },
              { xAxis: -report.var_95 },
            ],
          ],
        },
      },
    ],
  };
}

/** Ranks at most 15 plan lines by their reported CVaR contribution in INR. */
export function buildRiskContributionsOption(
  report: RiskReport,
  plan: PlanResponse,
  colors: Colors,
): ChartOption {
  const lines = [...report.contributions]
    .sort((a, b) => b.cvar_contribution - a.cvar_contribution)
    .slice(0, 15);
  return {
    grid: { left: 8, right: 24, top: 15, bottom: 25, containLabel: true },
    tooltip: {
      renderMode: 'richText',
      valueFormatter: (value) =>
        value == null ? '—' : formatINRWithExact(Number(value)),
    },
    xAxis: {
      type: 'value',
      name: 'CVaR contribution (INR)',
      axisLabel: { formatter: moneyAxis },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      axisLabel: { width: 200, overflow: 'truncate' },
      data: lines.map((item) => {
        const line = plan.lines.find((line) => line.line_id === item.line_id);
        return line
          ? `${line.product_name} · ${line.travel_week}`
          : item.line_id;
      }),
    },
    series: [
      {
        type: 'bar',
        name: 'CVaR contribution',
        itemStyle: { color: colors.red },
        data: lines.map((line) => line.cvar_contribution),
      },
    ],
  };
}

/** Plots profit in INR and demand in units against selling price, with exact current, optimal, market and cost references. */
export function buildPriceResponseOption(
  curve: PricingCurve,
  colors: Colors,
): ChartOption {
  const byPrice = new Map(curve.points.map((point) => [point.price, point]));
  return {
    grid: { left: 8, right: 15, top: 65, bottom: 65, containLabel: true },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      formatter: (params) => {
        const points = Array.isArray(params) ? params : [params];
        const first = points[0]?.value;
        const price = Array.isArray(first)
          ? formatINRWithExact(Number(first[0])) + ' / unit'
          : '';
        const point = Array.isArray(first)
          ? byPrice.get(Number(first[0]))
          : undefined;
        return [
          price,
          point?.in_support === false
            ? 'Extrapolated · outside fitted price support'
            : '',
          point?.within_guardrails === false
            ? 'Outside pricing guardrails'
            : '',
          ...points
            .filter((point) => point.seriesName !== 'Extrapolated price')
            .map((point) => {
              const value = Array.isArray(point.value)
                ? Number(point.value[1])
                : Number(point.value);
              return `${point.seriesName ?? ''}: ${point.seriesName === 'Expected demand' ? formatNumber(value, 1) + ' units' : formatINRWithExact(value)}`;
            }),
        ]
          .filter(Boolean)
          .join('\n');
      },
    },
    xAxis: {
      type: 'value',
      min: Math.min(
        curve.price_floor,
        curve.support_band?.min ?? curve.price_floor,
        curve.unit_cost,
        curve.market_rate,
        curve.current_price,
        curve.optimal_price,
        ...curve.points.map((point) => point.price),
      ),
      max: Math.max(
        curve.price_cap,
        curve.support_band?.max ?? curve.price_cap,
        curve.unit_cost,
        curve.market_rate,
        curve.current_price,
        curve.optimal_price,
        ...curve.points.map((point) => point.price),
      ),
      name: 'Selling price / unit (₹)',
      nameLocation: 'middle',
      nameGap: 35,
      axisLabel: { formatter: moneyAxis },
    },
    yAxis: [
      {
        type: 'value',
        name: 'Expected profit (₹)',
        axisLabel: { formatter: moneyAxis },
      },
      {
        type: 'value',
        name: 'Demand (units)',
        splitLine: { show: false },
        axisLabel: { formatter: (value: number) => formatNumber(value) },
      },
    ],
    series: [
      {
        type: 'line',
        name: 'Expected profit',
        smooth: false,
        itemStyle: { color: colors.coral },
        data: curve.points.map((point) => ({
          value: [point.price, point.expected_profit],
          tableNote: [
            point.in_support === false ? 'Extrapolated' : '',
            !point.within_guardrails ? 'Outside guardrails' : '',
          ]
            .filter(Boolean)
            .join(' · '),
        })),
        markArea: curve.support_band
          ? {
              silent: true,
              itemStyle: { color: colors.blue, opacity: 0.14 },
              label: {
                fontSize: 10,
                position: 'insideBottom',
                color: colors.muted,
              },
              data: [
                [
                  {
                    name: 'Fitted price support',
                    xAxis: curve.support_band.min,
                  },
                  { xAxis: curve.support_band.max },
                ],
              ],
            }
          : undefined,
        markLine: {
          symbol: 'none',
          data: [
            {
              name: 'Price floor',
              xAxis: curve.price_floor,
              label: { formatter: 'Floor', position: 'insideStartBottom' },
              lineStyle: { color: colors.red, type: 'dashed' },
            },
            {
              name: 'Price cap',
              xAxis: curve.price_cap,
              label: { formatter: 'Cap', position: 'insideEndBottom' },
              lineStyle: { color: colors.red, type: 'dashed' },
            },
            {
              name: 'Current price',
              xAxis: curve.current_price,
              label: { formatter: 'Current', position: 'insideStartTop' },
              lineStyle: { color: colors.muted },
            },
            {
              name: 'Optimal price',
              xAxis: curve.optimal_price,
              label: { formatter: 'Recommended', position: 'insideEndTop' },
              lineStyle: { color: colors.coral, width: 3 },
            },
            {
              name: 'Market rate',
              xAxis: curve.market_rate,
              label: { formatter: 'Market', position: 'insideEndBottom' },
              lineStyle: { color: colors.blue },
            },
            {
              name: 'Unit cost',
              xAxis: curve.unit_cost,
              label: { formatter: 'Unit cost', position: 'insideStartTop' },
              lineStyle: { color: colors.red },
            },
          ],
        },
      },
      {
        type: 'line',
        name: 'Expected demand',
        yAxisIndex: 1,
        smooth: false,
        itemStyle: { color: colors.blue },
        data: curve.points.map((point) => [point.price, point.expected_demand]),
      },
      {
        type: 'scatter',
        name: 'Extrapolated price',
        symbol: 'triangle',
        symbolSize: 8,
        itemStyle: { color: colors.red },
        data: curve.points
          .filter((point) => point.in_support === false)
          .map((point) => [point.price, point.expected_profit]),
      },
    ],
  };
}

/** Highlights the highest expected-value purchase week, using week zero for a buy-now recommendation. */
export function recommendedTimingWeek(timing: TimingAnalysis): number {
  if (timing.recommendation === 'buy_now') return 0;
  const future = timing.points.filter((point) => point.weeks_from_now > 0);
  return (
    future.reduce<(typeof future)[number] | undefined>(
      (best, point) =>
        !best || point.expected_value > best.expected_value ? point : best,
      undefined,
    )?.weeks_from_now ?? 0
  );
}

/** Uses separate INR cost and fractional availability axes over the reported upcoming purchase weeks. */
export function buildTimingOption(
  timing: TimingAnalysis,
  colors: Colors,
): ChartOption {
  const recommended = recommendedTimingWeek(timing);
  const expired =
    timing.weeks_until_expiry != null && timing.weeks_until_expiry < 0;
  return {
    grid: { left: 8, right: 12, top: 60, bottom: 45, containLabel: true },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      formatter: (params) => {
        const points = Array.isArray(params) ? params : [params];
        const first = points[0]?.value;
        const week = Array.isArray(first)
          ? 'Week ' + formatNumber(Number(first[0]))
          : '';
        return [
          week,
          ...points.map((point) => {
            const value = Array.isArray(point.value)
              ? Number(point.value[1])
              : Number(point.value);
            return `${point.seriesName ?? ''}: ${point.seriesName === 'Availability probability' ? formatPct(value) : formatINRWithExact(value)}`;
          }),
        ].join('\n');
      },
    },
    xAxis: {
      type: 'value',
      min: 0,
      minInterval: 1,
      name: 'Weeks from now',
      nameLocation: 'middle',
      nameGap: 30,
      axisLabel: { formatter: (value: number) => formatNumber(value) },
    },
    yAxis: [
      {
        type: 'value',
        name: 'Unit cost (₹)',
        scale: true,
        axisLabel: { formatter: moneyAxis },
      },
      {
        type: 'value',
        min: 0,
        max: 1,
        name: 'Availability',
        axisLabel: { formatter: (value: number) => formatPct(value, 0) },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        type: 'line',
        name: 'Expected unit cost',
        smooth: false,
        itemStyle: { color: colors.coral },
        data: timing.points.map((point) => [
          point.weeks_from_now,
          point.expected_unit_cost,
        ]),
        markArea: expired
          ? undefined
          : {
              itemStyle: { color: colors.coral, opacity: 0.12 },
              // In the plot's empty middle-left, clear of the axis titles and both lines.
              label: {
                position: 'insideLeft',
                distance: 6,
                color: colors.coral,
                fontSize: 11,
              },
              data: [
                [
                  {
                    name: 'Recommended week',
                    xAxis: Math.max(0, recommended - 0.25),
                  },
                  { xAxis: recommended + 0.25 },
                ],
              ],
            },
        markLine: expired
          ? undefined
          : {
              symbol: 'none',
              label: { show: false },
              data: [{ xAxis: recommended }],
              lineStyle: { color: colors.coral },
            },
      },
      {
        type: 'line',
        name: 'Availability probability',
        smooth: false,
        yAxisIndex: 1,
        itemStyle: { color: colors.blue },
        data: timing.points.map((point) => [
          point.weeks_from_now,
          point.availability_probability,
        ]),
      },
    ],
  };
}
