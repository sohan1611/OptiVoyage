import { use as registerECharts, registerMap } from 'echarts/core';
import { GeoComponent, VisualMapContinuousComponent } from 'echarts/components';

registerECharts([GeoComponent, VisualMapContinuousComponent]);
export { registerMap };
