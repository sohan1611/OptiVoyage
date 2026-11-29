import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Build identity shown in Settings; Render provides RENDER_GIT_COMMIT during builds.
  define: {
    __WEB_BUILD_SHA__: JSON.stringify(
      process.env.RENDER_GIT_COMMIT || process.env.VITE_BUILD_SHA || '',
    ),
  },
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8000' } },
  build: {
    rolldownOptions: {
      output: {
        strictExecutionOrder: true,
        codeSplitting: {
          includeDependenciesRecursively: false,
          groups: [
            {
              name: 'world-map',
              test: /[\\/](world-atlas|topojson-client)[\\/]|[\\/]assets[\\/]world-map\.ts$/,
              priority: 30,
            },
            {
              name: 'echarts-renderer',
              test: /[\\/]zrender[\\/]/,
              priority: 20,
            },
            {
              name: 'echarts-features',
              test: /[\\/]echarts[\\/]lib[\\/](chart|component|coord)[\\/](treemap|sankey|heatmap|custom|geo|dataZoom|visualMap|marker)[\\/]/,
              priority: 10,
              entriesAware: true,
            },
            { name: 'echarts', test: /[\\/]echarts[\\/]/ },
          ],
        },
      },
    },
  },
  test: {
    include: ['src/**/*.test.{ts,tsx}'],
    ...(process.env.GITHUB_ACTIONS
      ? { testTimeout: 30_000, hookTimeout: 30_000 }
      : {}),
    maxWorkers: 4,
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: true,
    restoreMocks: true,
  },
});
