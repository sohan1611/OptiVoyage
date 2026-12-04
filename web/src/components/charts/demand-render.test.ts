import './demand-runtime';
import './map-runtime';
import { describe, expect, it } from 'vitest';
import { setPlatformAPI } from 'echarts/core';
import { init, registerMap } from './echarts';
import { buildChartTheme, demandColors } from './theme';
import { buildDemandProvenanceOption } from './demand-provenance-options';
import { buildFanChartOption, buildHeatmapOption } from './demand-options';
import { buildDestinationMapOption } from './destination-map-options';
import { worldCountries } from '@/assets/world-map';
import { heatmap, itemForecasts } from '@/mocks/demand-fixtures';
import { meta } from '@/mocks/fixtures';

// SVG rendering uses deterministic text measurement without a browser canvas.
setPlatformAPI({ measureText: (text) => ({ width: text.length * 7 }) });
registerMap('world-110m', worldCountries);
describe('demand chart rendering', () => {
  it.each(['light', 'dark'] as const)(
    'renders the fan, grid and bundled map in %s mode',
    (mode) => {
      const colors = demandColors(mode);
      const options = [
        buildFanChartOption(itemForecasts[0]!, {
          colors,
          asOf: meta.dataset.as_of,
        }),
        buildDemandProvenanceOption(itemForecasts[0]!, colors),
        buildHeatmapOption(heatmap, { colors }),
        buildDestinationMapOption(heatmap, colors),
      ];
      for (const option of options) {
        const chart = init(null, buildChartTheme(mode), {
          renderer: 'svg',
          ssr: true,
          width: 900,
          height: 420,
        });
        try {
          chart.setOption({ ...option, animation: false });
          const svg = chart.renderToSVGString();
          expect(svg).toContain('<svg');
          expect(svg).toContain('<path');
          expect(svg).not.toContain('NaN');
        } finally {
          chart.dispose();
        }
      }
    },
  );
});
