import { EventsTable } from './events-table';
import { useMemo } from 'react';
import { format, parseISO } from 'date-fns';
import type { ItemForecast } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import type { DemandColors } from '@/components/charts/demand-options';
import {
  buildDemandProvenanceOption,
  buildDemandPickupOption,
} from '@/components/charts/demand-provenance-options';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { formatPct } from '@/lib/format';
import { demandProvenanceTerms } from '@/lib/glossary';

export function DemandProvenancePanels({
  item,
  colors,
  showEvents,
}: {
  item: ItemForecast;
  colors: DemandColors;
  showEvents: boolean;
}) {
  const provenance = useMemo(
    () => buildDemandProvenanceOption(item, colors, showEvents),
    [item, colors, showEvents],
  );
  const pickup = useMemo(
    () => buildDemandPickupOption(item.pickup_curve, colors),
    [item.pickup_curve, colors],
  );
  const asOf = format(parseISO(item.as_of), 'dd MMM yyyy');
  const driverWeek = format(parseISO(item.driver_week), 'dd MMM yyyy');
  const rate = item.pickup_curve.cancellation_rate;
  return (
    <>
      <Card appearance="section">
        <CardHeader>
          <CardTitle>Demand provenance</CardTitle>
          <p className="text-sm text-subtle">
            As of <time dateTime={item.as_of}>{asOf}</time>
          </p>
        </CardHeader>
        <CardContent className="space-y-4">
          {item.series.length ? (
            <EChart
              option={provenance}
              describeTimeRange
              tableSupplement={<EventsTable events={item.events} />}
              height={375}
              ariaLabel="Demand provenance by stay week"
              summary={
                'Observed net bookings, reconstructed demand, on-books inventory and P10 to P90 remaining demand as of ' +
                asOf +
                '. Triangles mark censoring corrections.'
              }
            />
          ) : (
            <EmptyState
              title="No demand provenance"
              description="Choose another product to inspect its observed bookings and remaining-demand forecast."
            />
          )}
          {item.events.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer font-medium">
                Event sources
              </summary>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-subtle">
                {item.events.map((event) => (
                  <li key={event.name + event.start_date}>
                    {event.name} · {event.source}
                  </li>
                ))}
              </ul>
            </details>
          )}
          <details className="text-sm">
            <summary className="cursor-pointer font-medium">
              How to read this
            </summary>
            <dl className="mt-3 grid gap-3 sm:grid-cols-2">
              {demandProvenanceTerms.map(([term, , definition]) => (
                <div key={term}>
                  <dt className="font-medium">{term}</dt>
                  <dd className="text-subtle">{definition}</dd>
                </div>
              ))}
            </dl>
          </details>
        </CardContent>
      </Card>
      <Card appearance="section">
        <CardHeader>
          <CardTitle>Booking pickup by lead time</CardTitle>
          <p className="text-sm text-subtle">
            Selected stay week ·{' '}
            <time dateTime={item.driver_week}>{driverWeek}</time>
          </p>
          <p className="text-sm text-subtle">
            Historical cancellation rate ·{' '}
            {rate == null
              ? (item.pickup_curve.cancellation_rate_reason ?? '—')
              : formatPct(rate)}
          </p>
        </CardHeader>
        <CardContent>
          {item.pickup_curve.points.length ? (
            <EChart
              option={pickup}
              height={295}
              ariaLabel="Booking pickup and comparable historical average"
              summary={
                'Cumulative net bookings by weeks before travel for ' +
                driverWeek +
                '. The chart tooltip and data table show the historical sample size at each lead.'
              }
            />
          ) : (
            <EmptyState
              title="No pickup observations yet"
              description="Choose another forecast week with booking history."
            />
          )}
        </CardContent>
      </Card>
    </>
  );
}
