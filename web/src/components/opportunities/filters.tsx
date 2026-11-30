import type { SortingState } from '@tanstack/react-table';
import type { Destination, OpportunityPage } from '@/api/types';
import { Button } from '@/components/ui/button';
import { Slider } from '@/components/ui/slider';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { formatNumber } from '@/lib/format';

const sorts = [
  { id: 'score', desc: true, label: 'Score descending' },
  { id: 'score', desc: false, label: 'Score ascending' },
  { id: 'rate_discount', desc: true, label: 'Largest discount first' },
  { id: 'margin', desc: true, label: 'Largest margin first' },
];

export type KindFilter = 'all' | OpportunityPage['items'][number]['kind'];
export function OpportunityFilters({
  destinations,
  destination,
  kind,
  minScore,
  onDestination,
  onKind,
  onScore,
  sorting,
  onSort,
  onReset,
}: {
  destinations: Destination[];
  destination: string;
  kind: KindFilter;
  minScore: number;
  onDestination: (value: string) => void;
  onKind: (value: KindFilter) => void;
  onScore: (value: number) => void;
  sorting: SortingState;
  onSort: (sorting: SortingState) => void;
  onReset: () => void;
}) {
  const currentSort = sorts.find(
    (sort) => sort.id === sorting[0]?.id && sort.desc === sorting[0].desc,
  );
  return (
    <div className="flex min-w-0 flex-wrap items-end gap-x-5 gap-y-4">
      <div className="w-full space-y-2 sm:w-48">
        <label
          htmlFor="opportunity-destination"
          className="text-sm font-medium"
        >
          Destination
        </label>
        <select
          id="opportunity-destination"
          className="h-9 w-full rounded-md border border-input bg-linen px-2 text-sm"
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
      <label className="grid gap-2 text-sm font-medium">
        Sort
        <select
          className="h-9 min-w-0 rounded-md border border-input bg-linen px-2"
          value={currentSort?.label ?? ''}
          onChange={(event) => {
            const sort = sorts.find(
              (item) => item.label === event.target.value,
            );
            if (sort) onSort([{ id: sort.id, desc: sort.desc }]);
          }}
        >
          {!currentSort && (
            <option value="" disabled>
              Sorted by table column
            </option>
          )}
          {sorts.map(({ label }) => (
            <option key={label}>{label}</option>
          ))}
        </select>
      </label>
      <Button size="sm" variant="outline" onClick={onReset}>
        Reset filters
      </Button>
    </div>
  );
}
