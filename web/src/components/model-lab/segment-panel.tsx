import { EmptyState } from '@/components/ui/empty-state';
import { useState } from 'react';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { ModelMetrics } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import {
  buildSegmentsOption,
  type ModelColors,
} from '@/components/charts/model-options';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { formatNumber, formatPct } from '@/lib/format';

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
        {!segments.length ? (
          <EmptyState
            title="No data available"
            description="No segment observations available. Review the overall forecast metrics or inspect a product in Demand Explorer."
          />
        ) : view === 'chart' ? (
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
          <div className="overflow-x-auto">
            <table
              className="w-full text-left text-sm tabular-nums"
              aria-label={title}
            >
              <thead className="bg-linen">
                <tr>
                  {['Segment', 'WAPE', 'Coverage', 'Rows'].map((label) => (
                    <th
                      key={label}
                      scope="col"
                      className="border-b p-2 font-medium"
                    >
                      <GlossaryLabel label={label} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {segments.map((segment) => (
                  <tr key={segment.segment}>
                    <th scope="row" className="border-b p-2 font-normal">
                      {segment.segment}
                    </th>
                    <td className="border-b p-2">{formatPct(segment.wape)}</td>
                    <td className="border-b p-2">
                      {formatPct(segment.coverage_p10_p90)}
                    </td>
                    <td className="border-b p-2">
                      {formatNumber(segment.rows)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
