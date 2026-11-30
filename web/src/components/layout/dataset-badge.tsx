import { format, parseISO } from 'date-fns';
import type { MetaResponse } from '@/api/types';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import { formatNumber } from '@/lib/format';
import { datasetDescription, simulationLabel } from '@/lib/provenance';

export function DatasetBadge({ meta }: { meta?: MetaResponse }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Dialog>
        <DialogTrigger asChild>
          <Button
            variant="outline"
            size="sm"
            title={simulationLabel(meta)}
            className="h-8 max-w-full gap-1.5 bg-linen px-2 text-xs font-medium whitespace-normal"
          >
            {meta && (
              <span
                aria-hidden="true"
                className={
                  meta.dataset.simulated
                    ? 'size-1.5 rounded-full bg-accent-text'
                    : 'size-1.5 rounded-full bg-chart-muted'
                }
              />
            )}
            {!meta
              ? 'Dataset'
              : meta.dataset.simulated
                ? 'Simulated market'
                : 'Imported data'}
          </Button>
        </DialogTrigger>
        <DialogContent className="max-w-sm">
          <DialogTitle>Dataset provenance</DialogTitle>
          <DialogDescription>{datasetDescription(meta)}</DialogDescription>
          <p className="text-sm font-medium">{simulationLabel(meta)}</p>
          {meta && (
            <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 text-sm">
              {[
                ['Destinations', formatNumber(meta.counts.destinations)],
                ['Suppliers', formatNumber(meta.counts.suppliers)],
                ['Hotel products', formatNumber(meta.counts.hotel_products)],
                ['Flight products', formatNumber(meta.counts.flight_products)],
                ['Open offers', formatNumber(meta.counts.open_offers)],
                ['Source', meta.dataset.source],
                ['Engine version', meta.engine_version],
              ].map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className="text-subtle">{label}</dt>
                  <dd className="font-mono">{value}</dd>
                </div>
              ))}
            </dl>
          )}
        </DialogContent>
      </Dialog>
      {meta && (
        <time dateTime={meta.dataset.as_of} className="text-xs text-subtle">
          As of {format(parseISO(meta.dataset.as_of), 'dd MMM yyyy')}
        </time>
      )}
    </div>
  );
}
