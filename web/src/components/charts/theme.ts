import { registerTheme } from './echarts';
import type { ResolvedTheme } from '@/app/theme-context';
const fallback = {
  light: {
    ink: '#1D1D21',
    muted: '#6E6E74',
    line: '#E4E2DD',
    card: '#FFFFFF',
    paper: '#F8F7F4',
    coral: '#EF7A57',
    blue: '#2F7FD1',
    green: '#2E8A5A',
    amber: '#E9A912',
    violet: '#7A4FB0',
    rose: '#E9566E',
  },
  dark: {
    ink: '#ECEBE8',
    muted: '#AAA8B2',
    line: '#2A2A2F',
    card: '#18181B',
    paper: '#111113',
    coral: '#F49578',
    blue: '#75ADE8',
    green: '#7AC99E',
    amber: '#F1C35A',
    violet: '#B598DD',
    rose: '#F28FA1',
  },
};
/** Resolves palette values at runtime so charts follow the active CSS theme. */
export function buildChartTheme(mode: ResolvedTheme) {
  const colors = fallback[mode];
  const css =
    typeof document === 'undefined' ||
    document.documentElement.classList.contains('dark') !== (mode === 'dark')
      ? null
      : getComputedStyle(document.documentElement);
  const get = (name: string, value: string) =>
    css?.getPropertyValue(name).trim() || value;
  const ink = get('--ink', colors.ink),
    muted = get('--text-muted', colors.muted),
    line = get('--line', colors.line),
    card = get('--card', colors.card);
  const font = "'Inter Variable', sans-serif";
  const axis = {
    axisLine: { lineStyle: { color: line } },
    axisTick: { show: false },
    axisLabel: { color: muted, fontFamily: font, fontSize: 12 },
    splitLine: { lineStyle: { color: line, type: 'dashed' } },
  };
  return {
    darkMode: mode === 'dark',
    color: [
      get('--chart-1', colors.coral),
      get('--chart-2', colors.blue),
      get('--chart-3', colors.green),
      get('--chart-4', colors.amber),
      get('--chart-5', colors.violet),
      get('--chart-6', colors.rose),
    ],
    backgroundColor: 'transparent',
    textStyle: { color: ink, fontFamily: font },
    title: {
      textStyle: { color: ink, fontFamily: font },
      subtextStyle: { color: muted },
    },
    legend: {
      textStyle: { color: muted, fontFamily: font },
      inactiveColor: line,
    },
    categoryAxis: { ...axis, splitLine: { show: false } },
    valueAxis: axis,
    logAxis: axis,
    timeAxis: axis,
    tooltip: {
      backgroundColor: card,
      borderColor: line,
      textStyle: { color: ink, fontFamily: font },
      extraCssText: 'border-radius: 10px; box-shadow: var(--shadow-2);',
      axisPointer: {
        lineStyle: { color: muted },
        crossStyle: { color: muted },
      },
    },
    line: { smooth: true, symbolSize: 6, lineStyle: { width: 2.5 } },
    bar: { barMaxWidth: 28, itemStyle: { borderRadius: [5, 5, 0, 0] } },
    visualMap: {
      color: [
        get('--chart-sequential-5', colors.coral),
        get('--chart-sequential-1', colors.paper),
      ],
      textStyle: { color: muted },
    },
  };
}
export function registerChartTheme(mode: ResolvedTheme): string {
  const name = 'optivoyage-' + mode;
  registerTheme(name, buildChartTheme(mode));
  return name;
}
/** Reads a chart token for options that need explicit colors, such as uncertainty bands. */
export function chartColor(token: string, mode: ResolvedTheme): string {
  const css =
    typeof document === 'undefined'
      ? null
      : getComputedStyle(document.documentElement);
  return css?.getPropertyValue(token).trim() || fallback[mode].blue;
}

/** Resolves explicit chart colours from the same palette as the registered theme. */
export function demandColors(mode: ResolvedTheme) {
  const theme = buildChartTheme(mode);
  const sequentialFallback =
    mode === 'dark'
      ? ['#38241e', '#73412e', '#b26243', '#f49578', '#fad3c5']
      : ['#fdece5', '#f9c5b4', '#f39c80', '#ef7a57', '#b94020'];
  const divergingFallback =
    mode === 'dark'
      ? ['#75ade8', '#375e8c', '#202024', '#9f5b43', '#f49578']
      : ['#235e9b', '#8fb9e4', '#f3f2ef', '#f39c80', '#b94020'];
  const css =
    typeof document === 'undefined'
      ? null
      : getComputedStyle(document.documentElement);
  const get = (token: string, value: string) =>
    css?.getPropertyValue(token).trim() || value;
  return {
    coral: theme.color[0]!,
    blue: theme.color[1]!,
    red: get('--destructive', fallback[mode].rose),
    muted: theme.legend.textStyle.color,
    sequential: sequentialFallback.map((value, i) =>
      get(`--chart-sequential-${i + 1}`, value),
    ),
    diverging: divergingFallback.map((value, i) =>
      get(`--chart-diverging-${i + 1}`, value),
    ),
    land: get('--paper', fallback[mode].paper),
    border: get('--line', fallback[mode].line),
  };
}
