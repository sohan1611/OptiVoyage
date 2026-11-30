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
    <Dialog>
      <DialogTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          aria-label={simulationLabel(meta)}
          title={simulationLabel(meta)}
          className="h-auto max-w-full gap-1.5 rounded-full border-transparent bg-canvas-strip px-3.5 py-2 text-xs font-semibold whitespace-normal hover:bg-lavender"
        >
          {meta && (
            <span
              aria-hidden="true"
              className={
                meta.dataset.simulated
                  ? 'size-1.5 rounded-full bg-amber'
                  : 'size-1.5 rounded-full bg-success'
              }
            />
          )}
          {meta
            ? `As of ${format(parseISO(meta.dataset.as_of), 'dd MMM yyyy')}`
            : 'Dataset'}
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
  );
}
