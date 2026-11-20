import './optimizer-runtime';
import { describe, expect, it } from 'vitest';
import { setPlatformAPI } from 'echarts/core';
import type {
  SankeySeriesOption,
  ScatterSeriesOption,
  TreemapSeriesOption,
} from 'echarts/charts';
import { toFrontierRequest } from '@/api/requests';
import { mockPlan } from '@/mocks/fixtures';
import { mockFrontier } from '@/mocks/optimizer-fixtures';
import {
  buildFrontierOption,
  buildSankeyOption,
  buildTreemapOption,
} from './optimizer-options';
import { buildChartTheme, demandColors } from './theme';
import { init } from './echarts';

const plan = mockPlan({ budget: 50_000_000 });
const frontier = mockFrontier(
  toFrontierRequest({ budget: plan.request.budget }),
);
const colors = demandColors('light');
type Node = { name: string; value: [number, number]; children: Node[] };

describe('optimizer chart options', () => {
  it('reconciles destination and product hierarchy spend and weighted ROI with the plan', () => {
    const series = (
      buildTreemapOption(plan, colors).series as TreemapSeriesOption[]
    )[0]!;
    const nodes = series.data as unknown as Node[];
    expect(nodes.reduce((sum, node) => sum + node.value[0], 0)).toBe(
      plan.metrics.spend,
    );
    for (const node of nodes) {
      expect(
        node.children.reduce((sum, child) => sum + child.value[0], 0),
      ).toBe(node.value[0]);
      const lines = plan.lines.filter(
        (line) => line.destination_name === node.name,
      );
      expect(node.value[1]).toBeCloseTo(
        lines.reduce((sum, line) => sum + line.expected_profit, 0) /
          node.value[0],
      );
      expect(node.children).toHaveLength(
        new Set(lines.map((line) => line.product_id)).size,
      );
    }
    expect(series.visualDimension).toBe(1);
  });
  it('conserves the budget, both kind flows and each destination, including unallocated money', () => {
    const series = (buildSankeyOption(plan).series as SankeySeriesOption[])[0]!;
    const links = series.links as {
      source: string;
      target: string;
      value: number;
    }[];
    const total = (predicate: (link: (typeof links)[number]) => boolean) =>
      links.filter(predicate).reduce((sum, link) => sum + link.value, 0);
    expect(total((link) => link.source === 'Budget')).toBe(plan.metrics.budget);
    expect(total((link) => link.target === 'Unallocated')).toBe(
      plan.metrics.budget - plan.metrics.spend,
    );
    for (const kind of ['Hotel rooms', 'Flight blocks'])
      expect(total((link) => link.target === kind)).toBe(
        total((link) => link.source === kind),
      );
    for (const slice of plan.allocation.by_destination)
      expect(total((link) => link.target === slice.label)).toBe(slice.spend);
  });
  it('marks the supplied knee and current lambda, interpolating only between computed points', () => {
    const series = buildFrontierOption(frontier, 0.75, colors)
      .series as ScatterSeriesOption[];
    const knee = frontier.points[frontier.knee_index]!;
    expect(
      series.find((item) => item.name === 'Recommended knee')?.data,
    ).toEqual([[knee.cvar_95, knee.expected_profit, knee.risk_aversion]]);
    const lower = frontier.points.find((point) => point.risk_aversion === 0.5)!;
    const upper = frontier.points.find((point) => point.risk_aversion === 1)!;
    expect(series.find((item) => item.name === 'Current λ')?.data).toEqual([
      [
        (lower.cvar_95 + upper.cvar_95) / 2,
        (lower.expected_profit + upper.expected_profit) / 2,
        0.75,
      ],
    ]);
    const exact = buildFrontierOption(frontier, 0.5, colors)
      .series as ScatterSeriesOption[];
    expect(exact.find((item) => item.name === 'Current λ')?.data).toEqual([
      [lower.cvar_95, lower.expected_profit, 0.5],
    ]);
  });
  it('renders empty allocation without invalid values', () => {
    const empty = mockPlan({
      budget: plan.request.budget,
      destination_ids: [],
    });
    expect(
      (buildTreemapOption(empty, colors).series as TreemapSeriesOption[])[0]
        ?.data,
    ).toEqual([]);
    expect(
      (buildSankeyOption(empty).series as SankeySeriesOption[])[0]?.links,
    ).toEqual([
      { source: 'Budget', target: 'Unallocated', value: empty.metrics.budget },
    ]);
  });
  it.each(['light', 'dark'] as const)(
    'renders all options as SVG in %s mode',
    (mode) => {
      setPlatformAPI({ measureText: (text) => ({ width: text.length * 7 }) });
      const palette = demandColors(mode);
      for (const option of [
        buildTreemapOption(plan, palette),
        buildSankeyOption(plan),
        buildFrontierOption(frontier, 0.5, palette),
      ]) {
        const chart = init(null, buildChartTheme(mode), {
          renderer: 'svg',
          ssr: true,
          width: 900,
          height: 420,
        });
        try {
          chart.setOption({ ...option, animation: false });
          const svg = chart.renderToSVGString();
          expect(svg).toContain('<path');
          expect(svg).not.toContain('NaN');
        } finally {
          chart.dispose();
        }
      }
    },
  );
});
