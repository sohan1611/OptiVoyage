import { use as registerECharts } from 'echarts/core';
import { CustomChart } from 'echarts/charts';
import { MarkLineComponent, MarkAreaComponent } from 'echarts/components';

registerECharts([CustomChart, MarkLineComponent, MarkAreaComponent]);
