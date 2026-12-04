import { buildChartTheme } from '@/components/charts/theme';
import { describe, expect, it } from 'vitest';
import css from './globals.css?raw';
function variables(mode: 'light' | 'dark'): Record<string, string> {
  const root = /:root\s*\{([\s\S]*?)\n\}/.exec(css)?.[1] ?? '';
  const dark = /\.dark\s*\{([\s\S]*?)\n\}/.exec(css)?.[1] ?? '';
  return Object.fromEntries(
    Array.from(
      (root + (mode === 'dark' ? dark : '')).matchAll(
        /(--[\w-]+):\s*([^;]+);/g,
      ),
      (match) => [match[1]!, match[2]!],
    ),
  );
}
function resolve(tokens: Record<string, string>, name: string): string {
  const value = tokens[name];
  if (!value) throw new Error('Missing design token ' + name);
  const reference = /^var\((--[\w-]+)\)$/.exec(value)?.[1];
  return reference ? resolve(tokens, reference) : value;
}
function luminance(color: string): number {
  const channels = color
    .slice(1)
    .match(/../g)
    ?.map((channel) => parseInt(channel, 16) / 255)
    .map((channel) =>
      channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
    );
  if (!channels || channels.length !== 3)
    throw new Error('Expected an opaque RGB token');
  return channels[0]! * 0.2126 + channels[1]! * 0.7152 + channels[2]! * 0.0722;
}
const textPairs = [
  ['--foreground', '--background'],
  ['--card-foreground', '--card'],
  ['--muted-foreground', '--muted'],
  ['--text-muted', '--card'],
  ['--text-muted', '--background'],
  ['--text-muted', '--secondary'],
  ['--foreground', '--card'],
  ['--card-foreground', '--background'],
  ['--primary-foreground', '--primary'],
  ['--primary', '--coral-tint'],
  ['--accent-foreground', '--accent'],
  ['--secondary-foreground', '--secondary'],
  ['--destructive-foreground', '--destructive'],
  ['--destructive', '--rose-tint'],
  ['--success-foreground', '--success'],
  ['--success', '--green-tint'],
  ['--info-foreground', '--info'],
  ['--info', '--blue-tint'],
  ['--warning-foreground', '--warning'],
  ['--warning', '--amber-tint'],
] as const;
describe.each(['light', 'dark'] as const)(
  '%s semantic text contrast',
  (mode) => {
    it.each(textPairs)('%s on %s meets WCAG AA', (foreground, background) => {
      const tokens = variables(mode);
      const fg = luminance(resolve(tokens, foreground));
      const bg = luminance(resolve(tokens, background));
      expect(
        (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05),
      ).toBeGreaterThanOrEqual(4.5);
    });
  },
);

const plotTokens = [
  '--chart-1',
  '--chart-2',
  '--chart-3',
  '--chart-4',
  '--chart-5',
  '--chart-6',
  '--destructive',
  '--chart-grid',
  '--ring',
  '--chart-brush',
];
describe.each(['light', 'dark'] as const)(
  '%s chart and focus contrast',
  (mode) => {
    const tokens = variables(mode);
    it('uses the checked tokens in chart axes, series and slider handles', () => {
      const theme = buildChartTheme(mode);
      expect(theme.valueAxis.axisLabel.color).toBe(
        resolve(tokens, '--text-muted'),
      );
      expect(theme.valueAxis.splitLine.lineStyle.color).toBe(
        resolve(tokens, '--chart-grid'),
      );
      expect(theme.dataZoom.handleStyle.borderColor).toBe(
        resolve(tokens, '--chart-brush'),
      );
      expect(theme.dataZoom.moveHandleStyle).toEqual({
        color: resolve(tokens, '--chart-brush'),
        opacity: 1,
      });
      expect(theme.color).toEqual(
        plotTokens.slice(0, 6).map((token) => resolve(tokens, token)),
      );
    });
    for (const surface of ['--background', '--card']) {
      it.each(plotTokens)('%s has 3:1 contrast on ' + surface, (token) => {
        const a = luminance(resolve(tokens, token));
        const b = luminance(resolve(tokens, surface));
        expect(
          (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05),
        ).toBeGreaterThanOrEqual(3);
      });
    }
  },
);
