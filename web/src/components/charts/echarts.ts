import {
  use as registerECharts,
  init,
  registerTheme,
  registerMap,
} from 'echarts/core';
import {
  LineChart,
  CustomChart,
  BarChart,
  ScatterChart,
  PieChart,
  HeatmapChart,
  TreemapChart,
  SankeyChart,
  MapChart,
  type LineSeriesOption,
  type CustomSeriesOption,
  type BarSeriesOption,
  type ScatterSeriesOption,
  type PieSeriesOption,
  type HeatmapSeriesOption,
  type TreemapSeriesOption,
  type SankeySeriesOption,
  type MapSeriesOption,
} from 'echarts/charts';
import {
  GeoComponent,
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
  type GeoComponentOption,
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
  CustomChart,
  BarChart,
  ScatterChart,
  PieChart,
  HeatmapChart,
  TreemapChart,
  SankeyChart,
  MapChart,
  GeoComponent,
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
export { init, registerTheme, registerMap };
export type { EChartsType } from 'echarts/core';
export type ChartOption = ComposeOption<
  | LineSeriesOption
  | CustomSeriesOption
  | BarSeriesOption
  | ScatterSeriesOption
  | PieSeriesOption
  | HeatmapSeriesOption
  | TreemapSeriesOption
  | SankeySeriesOption
  | MapSeriesOption
  | GeoComponentOption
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
