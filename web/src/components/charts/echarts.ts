import { use as registerECharts, init, registerTheme } from 'echarts/core';
import {
  LineChart,
  BarChart,
  ScatterChart,
  PieChart,
  HeatmapChart,
  TreemapChart,
  SankeyChart,
  MapChart,
  type LineSeriesOption,
  type BarSeriesOption,
  type ScatterSeriesOption,
  type PieSeriesOption,
  type HeatmapSeriesOption,
  type TreemapSeriesOption,
  type SankeySeriesOption,
  type MapSeriesOption,
} from 'echarts/charts';
import {
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  MarkLineComponent,
  MarkAreaComponent,
  VisualMapComponent,
  TitleComponent,
  DatasetComponent,
  AriaComponent,
  type GridComponentOption,
  type TooltipComponentOption,
  type LegendComponentOption,
  type DataZoomComponentOption,
  type MarkLineComponentOption,
  type MarkAreaComponentOption,
  type VisualMapComponentOption,
  type TitleComponentOption,
  type DatasetComponentOption,
  type AriaComponentOption,
} from 'echarts/components';
import { CanvasRenderer, SVGRenderer } from 'echarts/renderers';
import type { ComposeOption } from 'echarts/core';
registerECharts([
  LineChart,
  BarChart,
  ScatterChart,
  PieChart,
  HeatmapChart,
  TreemapChart,
  SankeyChart,
  MapChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  MarkLineComponent,
  MarkAreaComponent,
  VisualMapComponent,
  TitleComponent,
  DatasetComponent,
  AriaComponent,
  CanvasRenderer,
  SVGRenderer,
]);
export { init, registerTheme };
export type { EChartsType } from 'echarts/core';
export type ChartOption = ComposeOption<
  | LineSeriesOption
  | BarSeriesOption
  | ScatterSeriesOption
  | PieSeriesOption
  | HeatmapSeriesOption
  | TreemapSeriesOption
  | SankeySeriesOption
  | MapSeriesOption
  | GridComponentOption
  | TooltipComponentOption
  | LegendComponentOption
  | DataZoomComponentOption
  | MarkLineComponentOption
  | MarkAreaComponentOption
  | VisualMapComponentOption
  | TitleComponentOption
  | DatasetComponentOption
  | AriaComponentOption
>;
