import { use as registerECharts } from 'echarts/core';
import { HeatmapChart } from 'echarts/charts';
import {
  DataZoomComponent,
  VisualMapContinuousComponent,
  MarkLineComponent,
  MarkAreaComponent,
} from 'echarts/components';

registerECharts([
  HeatmapChart,
  DataZoomComponent,
  VisualMapContinuousComponent,
  MarkLineComponent,
  MarkAreaComponent,
]);
