import { registerTheme } from './echarts';
import type { ResolvedTheme } from '@/app/theme-context';
const fallback = {
  light: {
    ink: '#262521',
    muted: '#68645d',
    line: '#ded8ce',
    grid: '#928477',
    brush: '#796044',
    card: '#fcfbf9',
    paper: '#fcfbf9',
    champagne: '#a58b65',
    secondary: '#817a70',
    chart3: '#8e8074',
    chart4: '#8e7151',
    chart5: '#50493f',
    chart6: '#967c59',
    red: '#a33240',
  },
  dark: {
    ink: '#f1ebe2',
    muted: '#beb6a9',
    line: '#493f36',
    grid: '#817465',
    brush: '#cbb18a',
    card: '#2d2823',
    paper: '#211f1d',
    champagne: '#b89b6b',
    secondary: '#a49a8d',
    chart3: '#8b7e70',
    chart4: '#d2b894',
    chart5: '#ded4c5',
    chart6: '#a08462',
    red: '#f3a0a7',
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
    grid = get('--chart-grid', colors.grid),
    brush = get('--chart-brush', colors.brush),
    card = get('--card', colors.card);
  const font = "'Geist Variable', sans-serif";
  const axis = {
    axisLine: { lineStyle: { color: grid } },
    axisTick: { show: false },
    axisLabel: { color: muted, fontFamily: font, fontSize: 12 },
    splitLine: { lineStyle: { color: grid, type: 'dashed' } },
    nameTextStyle: { color: muted },
  };
  return {
    darkMode: mode === 'dark',
    color: [
      get('--chart-1', colors.champagne),
      get('--chart-2', colors.secondary),
      get('--chart-3', colors.chart3),
      get('--chart-4', colors.chart4),
      get('--chart-5', colors.chart5),
      get('--chart-6', colors.chart6),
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
      extraCssText: 'border-radius: 6px; box-shadow: var(--shadow-2);',
      axisPointer: {
        lineStyle: { color: muted },
        crossStyle: { color: muted },
      },
    },
    dataZoom: {
      borderColor: grid,
      backgroundColor: 'transparent',
      fillerColor: 'transparent',
      handleStyle: { color: brush, borderColor: brush },
      moveHandleStyle: { color: brush, opacity: 1 },
      dataBackground: { lineStyle: { color: grid }, areaStyle: { opacity: 0 } },
      selectedDataBackground: {
        lineStyle: { color: brush, width: 2 },
        areaStyle: { opacity: 0 },
      },
      textStyle: { color: muted },
    },
    line: { smooth: false, symbolSize: 6, lineStyle: { width: 2.5 } },
    bar: { barMaxWidth: 28, itemStyle: { borderRadius: [5, 5, 0, 0] } },
    visualMap: {
      color: [
        get('--chart-sequential-5', colors.champagne),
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
  return css?.getPropertyValue(token).trim() || fallback[mode].secondary;
}

/** Resolves explicit chart colours from the same palette as the registered theme. */
export function demandColors(mode: ResolvedTheme) {
  const theme = buildChartTheme(mode);
  const sequentialFallback =
    mode === 'dark'
      ? ['#4a3f34', '#6b5843', '#937555', '#bc9c6c', '#e6cfa2']
      : ['#f4f0e8', '#e1d5c2', '#c6ae88', '#a58b65', '#796044'];
  const divergingFallback =
    mode === 'dark'
      ? ['#beb6a9', '#72695e', '#2d2823', '#8e7151', '#d2b894']
      : ['#635c53', '#b8aca0', '#f3f1ec', '#c6ae88', '#796044'];
  const css =
    typeof document === 'undefined'
      ? null
      : getComputedStyle(document.documentElement);
  const get = (token: string, value: string) =>
    css?.getPropertyValue(token).trim() || value;
  return {
    coral: theme.color[0]!,
    blue: theme.color[1]!,
    red: get('--destructive', fallback[mode].red),
    muted: theme.legend.textStyle.color,
    sequential: sequentialFallback.map((value, i) =>
      get(`--chart-sequential-${i + 1}`, value),
    ),
    diverging: divergingFallback.map((value, i) =>
      get(`--chart-diverging-${i + 1}`, value),
    ),
    land: get('--paper', fallback[mode].paper),
    border: get('--line', fallback[mode].line),
    surface: get('--background', fallback[mode].paper),
  };
}
