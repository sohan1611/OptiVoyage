import type { Destination, OpportunityPage } from '@/api/types';
import { Button } from '@/components/ui/button';
import { Slider } from '@/components/ui/slider';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { formatNumber } from '@/lib/format';

export type KindFilter = 'all' | OpportunityPage['items'][number]['kind'];
export function OpportunityFilters({
  destinations,
  destination,
  kind,
  minScore,
  onDestination,
  onKind,
  onScore,
  onReset,
}: {
  destinations: Destination[];
  destination: string;
  kind: KindFilter;
  minScore: number;
  onDestination: (value: string) => void;
  onKind: (value: KindFilter) => void;
  onScore: (value: number) => void;
  onReset: () => void;
}) {
  return (
    <div className="flex flex-wrap items-end gap-5 rounded-xl border bg-card p-5">
      <div className="w-full space-y-2 sm:w-48">
        <label
          htmlFor="opportunity-destination"
          className="text-sm font-medium"
        >
          Destination
        </label>
        <select
          id="opportunity-destination"
          className="w-full rounded-md border bg-card p-2 text-sm"
          value={destination}
          onChange={(event) => onDestination(event.target.value)}
        >
          <option value="">All destinations</option>
          {destinations.map((item) => (
            <option key={item.destination_id} value={item.destination_id}>
              {item.name}
            </option>
          ))}
        </select>
      </div>
      <div className="space-y-2">
        <p id="opportunity-kind" className="text-sm font-medium">
          Inventory kind
        </p>
        <ToggleGroup
          type="single"
          value={kind}
          aria-labelledby="opportunity-kind"
          onValueChange={(value) => {
            if (
              value === 'all' ||
              value === 'hotel_room' ||
              value === 'flight_block'
            )
              onKind(value);
          }}
        >
          <ToggleGroupItem value="all">All kinds</ToggleGroupItem>
          <ToggleGroupItem value="hotel_room">Hotels</ToggleGroupItem>
          <ToggleGroupItem value="flight_block">Flights</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div className="w-full space-y-3 sm:w-52">
        <p className="text-sm font-medium">
          Minimum score{' '}
          <span className="tabular-nums">{formatNumber(minScore, 2)}</span>
        </p>
        <Slider
          aria-label="Minimum score"
          min={0}
          max={1}
          step={0.01}
          value={[minScore]}
          onValueChange={(values) => onScore(values[0] ?? 0)}
        />
      </div>
      <Button variant="outline" onClick={onReset}>
        Reset filters
      </Button>
    </div>
  );
}
