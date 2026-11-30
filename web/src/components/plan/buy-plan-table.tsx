import { SupplierLink } from '@/components/suppliers/supplier-link';
import { emptyPlanText } from '@/lib/solver';
import { SolverBadge } from './solver-badge';
import { useRef, useState } from 'react';
import { format, parseISO } from 'date-fns';
import {
  createSortedRowModel,
  rowSortingFeature,
  sortFns,
  tableFeatures,
  useTable,
  type ColumnDef,
} from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';
import type { MetaResponse, PlanLine, PlanResponse } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { GlossaryDefinition } from '@/components/ui/glossary';
import { Card, CardHeader, CardTitle } from '@/components/ui/card';
import { Amount } from '@/components/ui/amount';
import { formatNumber, formatPct } from '@/lib/format';
import { downloadPlanCsv } from './csv';
import type { OfferEdits } from './offer-controls';
import { LineDetails } from './line-details';

const features = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
  sortFns,
});
const columns: ColumnDef<typeof features, PlanLine>[] = [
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
    accessorKey: 'product_name',
    header: 'Product',
    cell: ({ row }) => (
      <button className="text-left font-medium text-info underline-offset-4 hover:underline">
        {row.original.product_name}
      </button>
    ),
  },
  {
    accessorKey: 'kind',
    header: 'Kind',
    cell: ({ row }) => (
      <Badge
        variant={row.original.kind === 'hotel_room' ? 'info' : 'secondary'}
      >
        {row.original.kind === 'hotel_room' ? 'Hotel room' : 'Flight block'}
      </Badge>
    ),
  },
  {
    accessorKey: 'travel_week',
    header: 'Travel week',
    cell: ({ row }) =>
      format(parseISO(row.original.travel_week), 'dd MMM yyyy'),
  },
  {
    accessorKey: 'quantity',
    header: 'Quantity',
    cell: ({ row }) => formatNumber(row.original.quantity),
  },
  {
    accessorKey: 'unit_cost',
    header: 'Unit cost',
    cell: ({ row }) => (
      <Amount value={row.original.unit_cost} options={{ compact: false }} />
    ),
  },
  {
    accessorKey: 'selling_price',
    header: 'Sell price',
    cell: ({ row }) => (
      <Amount value={row.original.selling_price} options={{ compact: false }} />
    ),
  },
  {
    accessorKey: 'spend',
    header: 'Spend',
    cell: ({ row }) => <Amount value={row.original.spend} />,
  },
  {
    accessorKey: 'expected_profit',
    header: 'Expected profit',
    cell: ({ row }) => <Amount value={row.original.expected_profit} />,
  },
  {
    accessorKey: 'sell_through_probability',
    header: 'Sell-through (%)',
    cell: ({ row }) => formatPct(row.original.sell_through_probability),
  },
  {
    accessorKey: 'buy_by',
    header: 'Buy by',
    cell: ({ row }) => format(parseISO(row.original.buy_by), 'dd MMM yyyy'),
  },
];
export function BuyPlanTable({
  plan,
  meta,
  exportAllowed = true,
  offerEdits,
  linkedLineId,
  onCloseLinkedLine,
}: {
  plan: PlanResponse;
  meta?: MetaResponse;
  exportAllowed?: boolean;
  offerEdits?: OfferEdits;
  linkedLineId?: string;
  onCloseLinkedLine?: () => void;
}) {
  const [selected, setSelected] = useState<PlanLine | null>(null);
  const linkedLine = linkedLineId
    ? plan.lines.find((line) => line.line_id === linkedLineId)
    : undefined;
  const scroll = useRef<HTMLDivElement>(null);
  const table = useTable({
    features,
    data: plan.lines,
    columns,
    getRowId: (line) => line.line_id,
    initialState: { sorting: [{ id: 'expected_profit', desc: true }] },
    enableSortingRemoval: false,
  });
  const rows = table.getRowModel().rows;
  const virtualized = rows.length > 100;
  // eslint-disable-next-line react-hooks/incompatible-library -- This component is intentionally not compiler-memoized; virtual rows must track scroll state.
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 52,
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
      <Card id="buy-plan" className="min-w-0 overflow-hidden">
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle>Buy plan</CardTitle>
            <div className="mt-2">
              <SolverBadge solver={plan.solver} />
            </div>
            <p className="mt-2 text-sm text-subtle">
              {formatNumber(plan.lines.length)} recommendations · Select a
              product for the full rationale
            </p>
            {plan.lines.length === 0 && (
              <p role="status" className="mt-2 text-sm">
                {plan.empty_reason
                  ? emptyPlanText(plan.empty_reason)
                  : 'This plan has no recommendations. Adjust the budget or filters in Optimizer Studio and run a new plan.'}
              </p>
            )}
          </div>
          <Button
            variant="outline"
            size="sm"
            disabled={!exportAllowed}
            onClick={() => downloadPlanCsv(plan.lines, plan.plan_id, meta)}
          >
            Export CSV
          </Button>
        </CardHeader>
        {/* eslint-disable jsx-a11y/no-noninteractive-tabindex -- Keyboard users need to focus the horizontal and vertical scroll region. */}
        <div
          ref={scroll}
          className="max-h-[620px] w-full overflow-auto"
          style={virtualized ? { height: 620 } : undefined}
          role="region"
          aria-label="Buy plan rows"
          tabIndex={0}
        >
          <table
            className="w-full min-w-[1350px] border-collapse text-left text-sm tabular-nums"
            aria-label="Buy plan"
            aria-rowcount={rows.length + 1}
          >
            <thead className="sticky top-0 z-10 bg-secondary">
              {table.getHeaderGroups().map((group) => (
                <tr key={group.id}>
                  {group.headers.map((header) => (
                    <th
                      key={header.id}
                      scope="col"
                      className="h-12 border-y px-4 font-medium whitespace-nowrap"
                      aria-sort={
                        header.column.getIsSorted() === 'desc'
                          ? 'descending'
                          : header.column.getIsSorted() === 'asc'
                            ? 'ascending'
                            : 'none'
                      }
                    >
                      <button
                        className="inline-flex items-center gap-2 py-3"
                        onClick={header.column.getToggleSortingHandler()}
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
                      {header.column.id === 'sell_through_probability' && (
                        <GlossaryDefinition label="Sell-through probability" />
                      )}
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody>
              {top > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={columns.length} style={{ height: top }} />
                </tr>
              )}
              {visible.map(({ row, index }) => (
                <tr
                  key={row.id}
                  aria-rowindex={index + 2}
                  data-line-id={row.original.line_id}
                  className="h-[52px] cursor-pointer border-b hover:bg-muted/70"
                  onClick={() => setSelected(row.original)}
                >
                  {row.getAllCells().map((cell) => (
                    <td
                      key={cell.id}
                      className="h-[52px] px-4 whitespace-nowrap"
                    >
                      <table.FlexRender cell={cell} />
                    </td>
                  ))}
                </tr>
              ))}
              {bottom > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={columns.length} style={{ height: bottom }} />
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {/* eslint-enable jsx-a11y/no-noninteractive-tabindex */}
      </Card>
      <LineDetails
        line={linkedLine ?? selected}
        offerEdits={offerEdits}
        onClose={() => {
          setSelected(null);
          if (linkedLine) onCloseLinkedLine?.();
        }}
      />
    </>
  );
}
