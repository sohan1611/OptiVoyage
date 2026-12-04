import { Link } from '@tanstack/react-router';
import { OrderDeadline } from '@/components/ui/order-deadline';
import { dueThisWeek } from '@/lib/order-deadline';
import { SupplierLink } from '@/components/suppliers/supplier-link';
import { emptyPlanText } from '@/lib/solver';
import { SolverBadge } from './solver-badge';
import { useRef, useState, type ReactNode } from 'react';
import { Download } from 'lucide-react';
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
    accessorKey: 'product_name',
    header: 'Product',
    cell: ({ row }) => (
      <button className="text-left font-medium text-coral-deep underline-offset-4 hover:underline">
        {row.original.product_name}
      </button>
    ),
  },
  {
    accessorKey: 'kind',
    header: 'Kind',
    cell: ({ row }) => (
      <span>
        {row.original.kind === 'hotel_room' ? 'Hotel room' : 'Flight block'}
      </span>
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
    accessorKey: 'order_deadline',
    header: 'Order by',
    cell: ({ row }) => (
      <OrderDeadline
        date={row.original.order_deadline}
        status={row.original.deadline_status}
      />
    ),
  },
];
export function BuyPlanTable({
  plan,
  meta,
  exportAllowed = true,
  offerEdits,
  linkedLineId,
  deadlineFilter,
  onCloseLinkedLine,
  actions,
  editorial = false,
  onPrint,
}: {
  plan: PlanResponse;
  meta?: MetaResponse;
  exportAllowed?: boolean;
  offerEdits?: OfferEdits;
  linkedLineId?: string;
  deadlineFilter?: 'due' | 'upcoming';
  onCloseLinkedLine?: () => void;
  actions?: ReactNode;
  editorial?: boolean;
  onPrint?: () => void;
}) {
  const [selected, setSelected] = useState<PlanLine | null>(null);
  const linkedLine = linkedLineId
    ? plan.lines.find((line) => line.line_id === linkedLineId)
    : undefined;
  const scroll = useRef<HTMLDivElement>(null);
  const upcoming =
    deadlineFilter === 'upcoming'
      ? plan.lines
          .filter((line) => line.deadline_status === 'upcoming')
          .map((line) => line.order_deadline)
          .sort()[0]
      : undefined;
  const lines =
    deadlineFilter === 'due'
      ? plan.lines.filter((line) => dueThisWeek(line.deadline_status))
      : deadlineFilter === 'upcoming'
        ? plan.lines.filter(
            (line) =>
              line.order_deadline === upcoming &&
              line.deadline_status === 'upcoming',
          )
        : plan.lines;
  const table = useTable({
    features,
    data: lines,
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
      <Card
        id="buy-plan"
        className={
          editorial
            ? 'min-w-0 scroll-mt-24 overflow-hidden rounded-none border-x-0 border-b-0 bg-transparent shadow-none'
            : 'min-w-0 overflow-hidden'
        }
      >
        <CardHeader
          className={
            editorial
              ? 'flex-row flex-wrap items-start justify-between gap-3 px-0 py-4'
              : 'flex-row flex-wrap items-start justify-between gap-3 p-6 sm:p-7'
          }
        >
          <div>
            <CardTitle className="text-xl">
              Buy Plan ({formatNumber(lines.length)} recommendations)
            </CardTitle>
            <p className="mt-1 text-sm text-subtle">
              Select a product for the full buying rationale
            </p>
            {deadlineFilter && (
              <p className="mt-2 text-sm">
                {deadlineFilter === 'due'
                  ? 'Due this week'
                  : 'Next upcoming deadline'}{' '}
                ·{' '}
                <Link
                  to="/app/command-center"
                  search={{ plan: plan.plan_id }}
                  hash="buy-plan"
                  className="text-info underline"
                >
                  Show all lines
                </Link>
              </p>
            )}
            <div className="mt-2">
              <SolverBadge solver={plan.solver} />
            </div>
            {plan.lines.length === 0 && (
              <p role="status" className="mt-2 text-sm">
                {plan.empty_reason
                  ? emptyPlanText(plan.empty_reason)
                  : 'This plan has no recommendations. Adjust the budget or filters in Optimizer Studio and run a new plan.'}
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {actions}
            <div
              role="group"
              aria-label={onPrint ? 'Download / print' : 'Download buy plan'}
              className="flex flex-wrap gap-2"
            >
              <Button
                variant="outline"
                size="sm"
                disabled={!exportAllowed}
                onClick={() => downloadPlanCsv(plan.lines, plan.plan_id, meta)}
              >
                <Download aria-hidden="true" />
                Export CSV
              </Button>
              {onPrint && (
                <Button variant="outline" size="sm" onClick={onPrint}>
                  Print plan
                </Button>
              )}
            </div>
          </div>
        </CardHeader>
        {/* eslint-disable jsx-a11y/no-noninteractive-tabindex -- Keyboard users need to focus the horizontal and vertical scroll region. */}
        <div
          ref={scroll}
          className={
            editorial
              ? 'max-h-[620px] w-full overflow-auto border-y'
              : 'max-h-[620px] w-full overflow-auto px-4 pb-4 sm:px-6 sm:pb-6'
          }
          style={virtualized ? { height: 620 } : undefined}
          role="region"
          aria-label="Buy plan rows"
          tabIndex={0}
        >
          <table
            className="w-full min-w-[1120px] border-collapse text-left text-sm tabular-nums"
            aria-label="Buy plan"
            aria-rowcount={rows.length + 1}
          >
            <thead className="sticky top-0 z-10 bg-card">
              {table.getHeaderGroups().map((group) => (
                <tr key={group.id}>
                  {group.headers.map((header) => (
                    <th
                      key={header.id}
                      scope="col"
                      className="h-12 bg-linen px-3 text-xs font-semibold whitespace-nowrap text-foreground"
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
                  className="h-14 cursor-pointer border-b border-line/70 hover:bg-canvas-strip/60"
                  onClick={() => setSelected(row.original)}
                >
                  {row.getAllCells().map((cell) => (
                    <td key={cell.id} className="h-14 px-3 whitespace-nowrap">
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
