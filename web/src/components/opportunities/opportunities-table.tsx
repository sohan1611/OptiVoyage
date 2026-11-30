import { SupplierLink } from '@/components/suppliers/supplier-link';
import { Amount } from '@/components/ui/amount';
import { useMemo, useRef, useState } from 'react';
import { format, parseISO } from 'date-fns';
import {
  createSortedRowModel,
  rowSortingFeature,
  sortFns,
  tableFeatures,
  useTable,
  type ColumnDef,
  type SortingState,
  type OnChangeFn,
} from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';
import type { OpportunityPage } from '@/api/types';
import { formatNumber, formatPct } from '@/lib/format';
import { OpportunityDetails } from './details';

type Opportunity = OpportunityPage['items'][number];
const features = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
  sortFns,
});
function columnsFor(
  items: Opportunity[],
  offset: number,
): ColumnDef<typeof features, Opportunity>[] {
  const ranks = new Map(
    [...items]
      .sort((a, b) => b.score - a.score)
      .map((item, index) => [item.item_id, index + offset + 1]),
  );
  return [
    {
      id: 'rank',
      header: 'Rank',
      accessorFn: (item) => ranks.get(item.item_id) ?? 0,
      cell: ({ row }) => formatNumber(ranks.get(row.original.item_id) ?? 0),
    },
    {
      accessorKey: 'product_name',
      header: 'Item',
      cell: ({ row }) => (
        <div>
          <button
            className="text-left font-medium text-info underline-offset-4 hover:underline"
            aria-label={
              'View ' +
              row.original.product_name +
              ', week of ' +
              row.original.travel_week
            }
          >
            {row.original.product_name}
          </button>
          <p className="mt-1 text-xs text-subtle">
            Week of {format(parseISO(row.original.travel_week), 'dd MMM yyyy')}{' '}
            · {row.original.kind === 'hotel_room' ? 'Hotel' : 'Flight'}
          </p>
        </div>
      ),
    },
    { accessorKey: 'destination_name', header: 'Destination' },
    {
      accessorKey: 'supplier_name',
      header: 'Supplier',
      cell: ({ row }) => (
        <SupplierLink
          id={row.original.supplier_id}
          name={row.original.supplier_name}
        />
      ),
    },
    {
      accessorKey: 'score',
      header: 'Score',
      cell: ({ row }) => formatNumber(row.original.score, 2),
    },
    {
      accessorKey: 'demand_p50',
      header: 'P50 demand',
      cell: ({ row }) => formatNumber(row.original.demand_p50),
    },
    {
      accessorKey: 'unit_cost',
      header: 'Unit cost',
      cell: ({ row }) => (
        <Amount value={row.original.unit_cost} options={{ compact: false }} />
      ),
    },
    {
      accessorKey: 'market_rate',
      header: 'Market rate',
      cell: ({ row }) => (
        <Amount value={row.original.market_rate} options={{ compact: false }} />
      ),
    },
    {
      accessorKey: 'rate_discount',
      header: 'Discount (%)',
      cell: ({ row }) => formatPct(row.original.rate_discount),
    },
    {
      accessorKey: 'margin',
      header: 'Margin',
      cell: ({ row }) => (
        <Amount value={row.original.margin} options={{ compact: false }} />
      ),
    },
    {
      accessorKey: 'sell_through_probability',
      header: 'Sell-through (%)',
      cell: ({ row }) => formatPct(row.original.sell_through_probability),
    },
    {
      id: 'reasons',
      header: 'Reasons',
      accessorFn: (item) =>
        item.reasons.map((reason) => reason.label).join(', '),
      cell: ({ row }) => (
        <div className="flex gap-2 text-xs text-subtle">
          {row.original.reasons.map((reason, index) => (
            <span key={reason.code + index} title={reason.code}>
              {reason.label}
            </span>
          ))}
        </div>
      ),
    },
  ];
}
export function OpportunitiesTable({
  items,
  sorting,
  onSortingChange,
  offset = 0,
  shortlist,
  onToggleOffer,
  asOf,
}: {
  items: Opportunity[];
  sorting: SortingState;
  onSortingChange: OnChangeFn<SortingState>;
  offset?: number;
  shortlist: string[];
  onToggleOffer: (offerId: string) => void;
  asOf?: string;
}) {
  const [selected, setSelected] = useState<Opportunity | null>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const columns = useMemo(() => columnsFor(items, offset), [items, offset]);
  const table = useTable({
    features,
    data: items,
    columns,
    getRowId: (item) => item.item_id,
    state: { sorting },
    onSortingChange,
    enableSortingRemoval: false,
  });
  const rows = table.getRowModel().rows;
  const virtualized = rows.length > 100;
  // eslint-disable-next-line react-hooks/incompatible-library -- Virtual rows must track scroll state; this component is not compiler-memoized.
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 72,
    overscan: 8,
    enabled: virtualized,
    scrollMargin: 48,
  });
  const virtual = virtualizer.getVirtualItems();
  const visible = virtualized
    ? virtual.map((item) => ({ row: rows[item.index]!, index: item.index }))
    : rows.map((row, index) => ({ row, index }));
  const top =
    virtualized && virtual.length ? Math.max(0, virtual[0]!.start - 48) : 0;
  const bottom =
    virtualized && virtual.length
      ? Math.max(0, virtualizer.getTotalSize() - virtual.at(-1)!.end + 48)
      : 0;
  return (
    <>
      {/* eslint-disable jsx-a11y/no-noninteractive-tabindex -- Keyboard users need access to the scrollable table region. */}
      <div
        ref={scroll}
        role="region"
        data-guided-demo="ranked-opportunities"
        aria-label="Opportunity rows"
        tabIndex={0}
        className="max-h-[620px] w-full overflow-auto border-y"
        style={virtualized ? { height: 620 } : undefined}
      >
        <table
          aria-label="Opportunities"
          aria-rowcount={rows.length + 1}
          className="w-full min-w-[1150px] border-collapse text-left text-sm tabular-nums"
        >
          <thead className="sticky top-0 z-10 bg-linen">
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                <th scope="col" className="border-b px-4 font-medium">
                  Shortlist
                </th>
                {group.headers.map((header) => (
                  <th
                    key={header.id}
                    scope="col"
                    className="h-12 border-b px-2 font-medium whitespace-nowrap"
                    aria-sort={
                      header.column.getIsSorted() === 'desc'
                        ? 'descending'
                        : header.column.getIsSorted() === 'asc'
                          ? 'ascending'
                          : 'none'
                    }
                  >
                    <button
                      onClick={header.column.getToggleSortingHandler()}
                      className="inline-flex items-center gap-2 py-3"
                    >
                      <table.FlexRender header={header} />
                      <span aria-hidden="true" className="text-subtle">
                        {header.column.getIsSorted() === 'desc'
                          ? '↓'
                          : header.column.getIsSorted() === 'asc'
                            ? '↑'
                            : '↕'}
                      </span>
                    </button>
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {top > 0 && (
              <tr aria-hidden="true">
                <td colSpan={columns.length + 1} style={{ height: top }} />
              </tr>
            )}
            {visible.map(({ row, index }) => (
              <tr
                key={row.id}
                aria-rowindex={index + 2}
                data-item-id={row.original.item_id}
                className="h-[72px] cursor-pointer border-b hover:bg-muted/70"
                onClick={(event) => {
                  trigger.current = event.currentTarget.querySelector('button');
                  setSelected(row.original);
                }}
              >
                <td className="px-4">
                  <input
                    type="checkbox"
                    aria-label={`Shortlist ${row.original.product_name}, week of ${row.original.travel_week}`}
                    className="size-4 accent-primary focus-visible:outline-2 focus-visible:outline-ring"
                    disabled={!row.original.offer_id}
                    checked={
                      row.original.offer_id != null &&
                      shortlist.includes(row.original.offer_id)
                    }
                    onClick={(event) => event.stopPropagation()}
                    onChange={() => {
                      if (row.original.offer_id)
                        onToggleOffer(row.original.offer_id);
                    }}
                  />
                </td>
                {row.getAllCells().map((cell) => (
                  <td key={cell.id} className="h-[72px] px-2 whitespace-nowrap">
                    <table.FlexRender cell={cell} />
                  </td>
                ))}
              </tr>
            ))}
            {bottom > 0 && (
              <tr aria-hidden="true">
                <td colSpan={columns.length + 1} style={{ height: bottom }} />
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {/* eslint-enable jsx-a11y/no-noninteractive-tabindex */}
      <OpportunityDetails
        item={selected}
        asOf={asOf}
        shortlisted={
          selected?.offer_id != null && shortlist.includes(selected.offer_id)
        }
        onToggleOffer={onToggleOffer}
        onClose={() => setSelected(null)}
        restoreFocus={() => trigger.current?.focus()}
      />
    </>
  );
}
