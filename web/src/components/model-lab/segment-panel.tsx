import { EmptyState } from '@/components/ui/empty-state';
import { useId, useState } from 'react';
import { ArrowDown, ArrowUp } from 'lucide-react';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { ModelMetrics } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import {
  buildSegmentsOption,
  type ModelColors,
} from '@/components/charts/model-options';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { Badge } from '@/components/ui/badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatNumber, formatPct, formatUnits } from '@/lib/format';

type Segments = ModelMetrics['by_lead'];

function WapeDifference({
  wape,
  baseline,
}: {
  wape: number;
  baseline?: number | null;
}) {
  if (baseline == null) return formatPct(null);
  const points = Math.abs(wape - baseline) * 100;
  if (points < 0.05) return 'Equal at 0.1 pp precision';
  const lower = wape < baseline;
  const Arrow = lower ? ArrowDown : ArrowUp;
  return (
    <span className="inline-flex items-center gap-1">
      <Arrow className="size-3 shrink-0" aria-hidden="true" />
      <span>
        {formatNumber(points, 1)} pp {lower ? 'lower' : 'higher'}
      </span>
    </span>
  );
}

export function SegmentTable({
  title,
  segments,
  showBaseline = true,
}: {
  title: string;
  segments: Segments;
  showBaseline?: boolean;
}) {
  const supportNote = useId();
  if (!segments.length)
    return (
      <EmptyState
        title="No data available"
        description="No segment observations available. Review the overall forecast metrics or inspect a product in Demand Explorer."
      />
    );
  const columns = [
    'Segment',
    'Model WAPE',
    ...(showBaseline ? ['Seasonal-naive WAPE', 'WAPE difference'] : []),
    'Bias',
    'P10–P90 coverage',
    'Rows',
  ];
  const hasLowSupport = segments.some((segment) => segment.low_support);
  return (
    <>
      <Table aria-label={title} className="text-left">
        <TableHeader>
          <TableRow>
            {columns.map((label) => (
              <TableHead key={label} scope="col" className="px-2 py-2">
                <GlossaryLabel label={label} />
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {segments.map((segment) => {
            const lead = /^lead (\d+)$/.exec(segment.segment);
            return (
              <TableRow key={segment.segment}>
                <TableHead
                  scope="row"
                  className="px-2 py-2 font-medium text-foreground"
                >
                  {lead
                    ? formatUnits(Number(lead[1]), 'weeks')
                    : segment.segment}
                  {segment.low_support && (
                    <Badge
                      variant="outline"
                      className="mt-1 block whitespace-nowrap"
                      aria-describedby={supportNote}
                    >
                      Low support
                    </Badge>
                  )}
                </TableHead>
                <TableCell className="px-2">
                  {formatPct(segment.wape)}
                </TableCell>
                {showBaseline && (
                  <>
                    <TableCell className="px-2">
                      {formatPct(segment.baseline_wape_seasonal_naive)}
                    </TableCell>
                    <TableCell className="px-2">
                      <WapeDifference
                        wape={segment.wape}
                        baseline={segment.baseline_wape_seasonal_naive}
                      />
                    </TableCell>
                  </>
                )}
                <TableCell className="px-2">
                  {formatPct(segment.bias)}
                </TableCell>
                <TableCell className="px-2">
                  {formatPct(segment.coverage_p10_p90)}
                </TableCell>
                <TableCell className="px-2">
                  {formatNumber(segment.rows)}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      {hasLowSupport && (
        <p id={supportNote} className="mt-2 text-xs text-subtle">
          Low support means fewer than 200 rows. Estimates can vary more with
          smaller samples.
        </p>
      )}
    </>
  );
}

export function SegmentPanel({
  title,
  segments,
  colors,
}: {
  title: string;
  segments: ModelMetrics['by_lead'];
  colors: ModelColors;
}) {
  const [view, setView] = useState('table');
  return (
    <Card appearance="section">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
        <CardTitle>{title}</CardTitle>
        <ToggleGroup
          type="single"
          value={view}
          onValueChange={(value) => {
            if (value) setView(value);
          }}
          aria-label={title + ' view'}
        >
          <ToggleGroupItem value="chart">
            Chart<span className="sr-only">: {title}</span>
          </ToggleGroupItem>
          <ToggleGroupItem value="table">
            Table<span className="sr-only">: {title}</span>
          </ToggleGroupItem>
        </ToggleGroup>
      </CardHeader>
      <CardContent>
        {segments.length > 0 && view === 'chart' ? (
          <>
            <EChart
              option={buildSegmentsOption(segments, colors)}
              ariaLabel={title + ': WAPE and P10–P90 coverage'}
              summary={segments
                .map(
                  (segment) =>
                    segment.segment +
                    ': WAPE ' +
                    formatPct(segment.wape) +
                    ', coverage ' +
                    formatPct(segment.coverage_p10_p90) +
                    ', ' +
                    formatNumber(segment.rows) +
                    ' observations.',
                )
                .join(' ')}
            />
            <p className="sr-only">
              {segments
                .map(
                  (segment) =>
                    segment.segment +
                    ': WAPE ' +
                    formatPct(segment.wape) +
                    ', coverage ' +
                    formatPct(segment.coverage_p10_p90) +
                    ', ' +
                    formatNumber(segment.rows) +
                    ' observations.',
                )
                .join(' ')}
            </p>
          </>
        ) : (
          <SegmentTable title={title} segments={segments} />
        )}
      </CardContent>
    </Card>
  );
}
