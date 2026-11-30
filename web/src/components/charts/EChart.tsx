import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { init, type ChartOption, type EChartsType } from './echarts';
import { registerChartTheme } from './theme';
import { chartData, formatChartDatum, legendWithUnits } from './chart-data';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableHead,
  TableHeader,
  TableBody,
  TableRow,
  TableCell,
  TableCaption,
} from '@/components/ui/table';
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
  const tableId = useId();
  const [showTable, setShowTable] = useState(false);
  const data = useMemo(() => chartData(option), [option]);
  const displayOption = useMemo<ChartOption>(
    () => ({ ...option, legend: legendWithUnits(option) }),
    [option],
  );
  const element = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);
  const { resolvedTheme } = useTheme();
  const [reduce, setReduce] = useState(reducedMotion);
  // Keep the latest inputs for theme-driven reconstruction without rebuilding on every update.
  const latest = useRef({
    option: displayOption,
    loading,
    onEvents,
    reduce,
    ariaLabel,
    summary,
  });
  useEffect(() => {
    latest.current = {
      option: displayOption,
      loading,
      onEvents,
      reduce,
      ariaLabel,
      summary,
    };
  }, [displayOption, loading, onEvents, reduce, ariaLabel, summary]);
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
  }, [resolvedTheme, showTable]);
  useEffect(() => {
    chart.current?.setOption(
      {
        ...displayOption,
        animation: !reduce && Boolean(displayOption.animation ?? true),
        aria: { enabled: true, label: { description: ariaLabel } },
      },
      { notMerge: true },
    );
  }, [displayOption, reduce, ariaLabel, summary, resolvedTheme, showTable]);
  useEffect(() => {
    if (loading) chart.current?.showLoading();
    else chart.current?.hideLoading();
  }, [loading, resolvedTheme, showTable]);
  useEffect(() => {
    const instance = chart.current;
    if (!instance || !onEvents) return;
    for (const [event, handler] of Object.entries(onEvents))
      instance.on(event, handler);
    return () => {
      if (chart.current !== instance) return;
      for (const [event, handler] of Object.entries(onEvents))
        instance.off(event, handler);
    };
  }, [onEvents, resolvedTheme, showTable]);
  return (
    <div className="chart-container min-w-0 border-t pt-3">
      <Button
        size="sm"
        variant="outline"
        className="mb-2 ml-auto flex bg-linen"
        aria-controls={tableId}
        aria-expanded={showTable}
        onClick={() => setShowTable((shown) => !shown)}
      >
        {showTable ? 'View as chart' : 'View as table'}
      </Button>
      <div id={tableId} hidden={!showTable}>
        {showTable &&
          (loading ? (
            <p role="status" className="text-sm text-subtle">
              Loading chart data…
            </p>
          ) : data.rows.length ? (
            <Table aria-label={ariaLabel + ' data'} className="text-left">
              <TableCaption>{ariaLabel} data</TableCaption>
              <TableHeader>
                <TableRow>
                  {data.headings.map((heading, index) => (
                    <TableHead key={index} scope="col">
                      {heading}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.rows.map((row, index) => (
                  <TableRow key={index}>
                    <TableHead scope="row">
                      {row[0] && formatChartDatum(row[0])}
                    </TableHead>
                    {row.slice(1).map((datum, column) => (
                      <TableCell key={column}>
                        {formatChartDatum(datum)}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <p className="text-sm text-subtle">
              No chart data to display. Check the selection or load a plan with
              results.
            </p>
          ))}
      </div>
      {!showTable && !loading && data.rows.length === 0 && (
        <p className="text-sm text-subtle">
          No chart data to display. Check the selection or load a plan with
          results.
        </p>
      )}
      {!showTable && (
        <div
          ref={element}
          role="img"
          aria-label={ariaLabel}
          aria-describedby={summaryId}
          aria-busy={loading}
          style={{
            height: !loading && !data.rows.length ? 0 : height,
            width: '100%',
            minWidth: 0,
          }}
        />
      )}
      <p id={summaryId} className="sr-only">
        {summary}
      </p>
    </div>
  );
}
