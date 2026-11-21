import { useEffect, useId, useRef, useState } from 'react';
import { init, type ChartOption, type EChartsType } from './echarts';
import { registerChartTheme } from './theme';
import { useTheme } from '@/app/theme-context';
export type ChartEvents = Record<string, (params: unknown) => void>;
export type EChartProps = {
  option: ChartOption;
  height?: number | string;
  loading?: boolean;
  onEvents?: ChartEvents;
  ariaLabel: string;
  summary: string;
};
function reducedMotion() {
  return (
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}
export function EChart({
  option,
  height = 300,
  loading = false,
  onEvents,
  ariaLabel,
  summary,
}: EChartProps) {
  const summaryId = useId();
  const element = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);
  const { resolvedTheme } = useTheme();
  const [reduce, setReduce] = useState(reducedMotion);
  // Keep the latest inputs for theme-driven reconstruction without rebuilding on every update.
  const latest = useRef({
    option,
    loading,
    onEvents,
    reduce,
    ariaLabel,
    summary,
  });
  useEffect(() => {
    latest.current = { option, loading, onEvents, reduce, ariaLabel, summary };
  }, [option, loading, onEvents, reduce, ariaLabel, summary]);
  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = (event: MediaQueryListEvent) => setReduce(event.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  useEffect(() => {
    if (!element.current) return;
    const instance = init(element.current, registerChartTheme(resolvedTheme), {
      renderer: 'svg',
    });
    chart.current = instance;
    const current = latest.current;
    instance.setOption(
      {
        ...current.option,
        animation: !current.reduce && Boolean(current.option.animation ?? true),
        aria: { enabled: true, label: { description: current.ariaLabel } },
      },
      { notMerge: true },
    );
    if (current.loading) instance.showLoading();
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(element.current);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, [resolvedTheme]);
  useEffect(() => {
    chart.current?.setOption(
      {
        ...option,
        animation: !reduce && Boolean(option.animation ?? true),
        aria: { enabled: true, label: { description: ariaLabel } },
      },
      { notMerge: true },
    );
  }, [option, reduce, ariaLabel, summary, resolvedTheme]);
  useEffect(() => {
    if (loading) chart.current?.showLoading();
    else chart.current?.hideLoading();
  }, [loading, resolvedTheme]);
  useEffect(() => {
    const instance = chart.current;
    if (!instance || !onEvents) return;
    for (const [event, handler] of Object.entries(onEvents))
      instance.on(event, handler);
    return () => {
      for (const [event, handler] of Object.entries(onEvents))
        instance.off(event, handler);
    };
  }, [onEvents, resolvedTheme]);
  return (
    <div className="chart-container min-w-0">
      <div
        ref={element}
        role="img"
        aria-label={ariaLabel}
        aria-describedby={summaryId}
        aria-busy={loading}
        style={{ height, width: '100%', minWidth: 0 }}
      />
      <p id={summaryId} className="sr-only">
        {summary}
      </p>
    </div>
  );
}
