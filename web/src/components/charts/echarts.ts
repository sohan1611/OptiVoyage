import {
  use as registerECharts,
  init,
  registerTheme,
  registerMap,
} from 'echarts/core';
import {
  LineChart,
  BarChart,
  ScatterChart,
  type LineSeriesOption,
  type CustomSeriesOption,
  type BarSeriesOption,
  type ScatterSeriesOption,
  type HeatmapSeriesOption,
  type TreemapSeriesOption,
  type SankeySeriesOption,
} from 'echarts/charts';
import {
  AriaComponent,
  GridComponent,
  TooltipComponent,
  LegendScrollComponent,
  type GeoComponentOption,
  type GridComponentOption,
  type TooltipComponentOption,
  type LegendComponentOption,
  type DataZoomComponentOption,
  type MarkLineComponentOption,
  type MarkAreaComponentOption,
  type VisualMapComponentOption,
  type AriaComponentOption,
} from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import type { ComposeOption } from 'echarts/core';
registerECharts([
  LineChart,
  BarChart,
  ScatterChart,
  AriaComponent,
  GridComponent,
  TooltipComponent,
  LegendScrollComponent,
  SVGRenderer,
]);
export { init, registerTheme, registerMap };
export type { EChartsType } from 'echarts/core';
export type ChartOption = ComposeOption<
  | LineSeriesOption
  | CustomSeriesOption
  | BarSeriesOption
  | ScatterSeriesOption
  | HeatmapSeriesOption
  | TreemapSeriesOption
  | SankeySeriesOption
  | GeoComponentOption
  | GridComponentOption
  | TooltipComponentOption
  | LegendComponentOption
  | DataZoomComponentOption
  | MarkLineComponentOption
  | MarkAreaComponentOption
  | VisualMapComponentOption
  | AriaComponentOption
>;
