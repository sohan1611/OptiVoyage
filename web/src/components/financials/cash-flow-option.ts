import { format, parseISO } from 'date-fns';
import type { PlanFinancials } from '@/api/types';
import type { ChartOption } from '@/components/charts/echarts';
import { formatExactINR, formatINR } from '@/lib/format';

export function buildCashFlowOption(
  weeks: PlanFinancials['cash_flow'],
): ChartOption {
  return {
    grid: { left: 4, right: 12, top: 50, bottom: 20, containLabel: true },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      valueFormatter: (value) => formatExactINR(Number(value)),
    },
    xAxis: {
      type: 'category',
      name: 'Projected week',
      data: weeks.map(({ week }) => week),
      axisLabel: {
        formatter: (date: string) => format(parseISO(date), 'dd MMM'),
      },
    },
    yAxis: {
      type: 'value',
      name: 'INR',
      axisLabel: {
        formatter: (value: number) =>
          formatINR(value, { compact: true, decimals: 0 }),
      },
    },
    series: [
      {
        type: 'bar',
        name: 'Outflow',
        data: weeks.map(({ outflows, unscheduled_outflows }) => ({
          value: outflows,
          tableNote:
            unscheduled_outflows > 0
              ? 'Includes reserve ' + formatExactINR(unscheduled_outflows)
              : undefined,
        })),
      },
      {
        type: 'bar',
        name: 'Inflow',
        data: weeks.map(({ inflows }) => inflows),
      },
      {
        type: 'line',
        name: 'Running balance',
        smooth: false,
        data: weeks.map(({ running_balance }) => running_balance),
      },
    ],
  };
}
