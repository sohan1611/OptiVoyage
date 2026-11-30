import { useState } from 'react';
import { format, parseISO } from 'date-fns';
import { useInventoryLedger } from '@/api/operations-hooks';
import type { InventoryLedger, PlanResponse, SimSession } from '@/api/types';
import { kindLabel } from '@/components/suppliers/labels';
import { Amount } from '@/components/ui/amount';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { downloadCsv, encodeCsv } from '@/lib/csv';
import { formatNumber, formatPct } from '@/lib/format';

type LedgerRow = InventoryLedger['rows'][number];

const movements = [
  ['purchased_units', 'Purchased'],
  ['topped_up_units', 'Topped up'],
  ['sold_units', 'Sold (net)'],
  ['cancelled_units', 'Cancelled'],
  ['released_units', 'Released'],
  ['resold_units', 'Resold'],
  ['remaining_unsold_units', 'Remaining unsold'],
  ['expired_units', 'Expired'],
  ['salvaged_units', 'Salvaged'],
  ['projected_unsold_units', 'Projected unsold'],
] as const;
const money = [
  ['cost_inr', 'Cost (INR)'],
  ['revenue_inr', 'Revenue (INR)'],
  ['profit_inr', 'Profit (INR)'],
] as const;

const filterStyle =
  'h-10 min-w-0 w-full rounded-md border bg-card px-3 text-sm';

export function InventoryLedgerPanel({
  session,
  plan,
}: {
  session: SimSession;
  plan: PlanResponse;
}) {
  const query = useInventoryLedger(session);
  const [supplier, setSupplier] = useState('');
  const [kind, setKind] = useState('');
  const ledger = query.data;
  if (!ledger || query.error) {
    return (
      <QueryState
        label="inventory ledger"
        error={query.error}
        retry={() => void query.refetch()}
      />
    );
  }

  const products = new Map(
    plan.lines.map((line) => [line.product_id, line.product_name]),
  );
  const names = new Map(
    plan.lines.map((line) => [line.supplier_id, line.supplier_name]),
  );
  const supplierName = (id: string) => names.get(id) ?? id;
  const suppliers = [
    ...new Set(ledger.rows.map((row) => row.supplier_id)),
  ].sort((a, b) => supplierName(a).localeCompare(supplierName(b)));
  const kinds = [...new Set(ledger.rows.map((row) => row.kind))];
  const rows = ledger.rows.filter(
    (row) =>
      (!supplier || row.supplier_id === supplier) &&
      (!kind || row.kind === kind),
  );
  const { totals } = ledger;
  const selectedFilter = Boolean(supplier || kind);

  const exportLedger = () => {
    const unitCells = (row: LedgerRow | InventoryLedger['totals']) =>
      movements.map(([key]) => row[key] ?? '');
    const moneyCells = (row: LedgerRow | InventoryLedger['totals']) =>
      money.map(([key]) => row[key]);
    downloadCsv(
      'optivoyage-ledger-' + ledger.session_id + '.csv',
      encodeCsv([
        ['Session', ledger.session_id],
        ['Plan', ledger.plan_id],
        ['Current week', ledger.current_week],
        ['Revealed through', ledger.revealed_week],
        [
          'Product ID',
          'Travel week',
          'Supplier ID',
          'Kind',
          ...movements.map(([, heading]) => heading),
          'Cancellation reason',
          ...money.map(([, heading]) => heading),
          'Untouched plan profit (INR)',
          'Sell-through to date (fraction)',
        ],
        ...rows.map((row) => [
          row.product_id,
          row.travel_week,
          row.supplier_id,
          row.kind,
          ...unitCells(row),
          row.cancellation_reason ?? '',
          ...moneyCells(row),
          '',
          '',
        ]),
        [
          'Session totals',
          '',
          '',
          '',
          ...unitCells(totals),
          '',
          ...moneyCells(totals),
          totals.static_plan_profit,
          totals.sell_through_to_date,
        ],
      ]),
    );
  };

  return (
    <Card appearance="section" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">
          Inventory ledger
        </h2>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={exportLedger}
        >
          Download ledger CSV
        </Button>
      </div>
      <p className="text-sm text-subtle">
        Movements through{' '}
        <time dateTime={ledger.revealed_week}>
          {format(parseISO(ledger.revealed_week), 'dd MMM yyyy')}
        </time>
        . Units are room-nights or seats. Sales and revenue are net of
        cancellations.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="grid gap-2 text-sm font-medium">
          Supplier
          <select
            className={filterStyle}
            value={supplier}
            onChange={(event) => setSupplier(event.target.value)}
          >
            <option value="">All suppliers</option>
            {suppliers.map((id) => (
              <option key={id} value={id}>
                {supplierName(id)}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-2 text-sm font-medium">
          Inventory kind
          <select
            className={filterStyle}
            value={kind}
            onChange={(event) => setKind(event.target.value)}
          >
            <option value="">All kinds</option>
            {kinds.map((value) => (
              <option key={value} value={value}>
                {kindLabel(value)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="text-sm text-subtle">
        {selectedFilter
          ? 'Filters apply to the rows and CSV detail. Session totals always cover the full session.'
          : 'Session totals use the same accounting as the KPIs above.'}
      </p>
      {!rows.length && (
        <EmptyState
          title="No ledger rows match"
          description={
            selectedFilter
              ? 'Clear one or both filters to review more inventory.'
              : 'Choose a session with committed inventory.'
          }
        />
      )}
      <Table aria-label="Inventory movements">
        <TableHeader>
          <TableRow>
            {[
              'Product',
              'Travel week',
              'Supplier',
              'Kind',
              ...movements.map(([, heading]) => heading),
              ...money.map(([, heading]) => heading),
              'Untouched plan profit (INR)',
              'Sell-through to date',
            ].map((heading) => (
              <TableHead
                key={heading}
                scope="col"
                className="whitespace-nowrap"
              >
                {heading}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow
              key={row.product_id + row.travel_week}
              className="whitespace-nowrap"
            >
              <TableHead scope="row">
                {products.get(row.product_id) ?? row.product_id}
              </TableHead>
              <TableCell>
                {format(parseISO(row.travel_week), 'dd MMM yyyy')}
              </TableCell>
              <TableCell>{supplierName(row.supplier_id)}</TableCell>
              <TableCell>{kindLabel(row.kind)}</TableCell>
              {movements.map(([key]) => (
                <TableCell key={key}>
                  {row[key] == null ? (
                    <span className="block min-w-40 whitespace-normal">
                      {row.cancellation_reason ?? '—'}
                    </span>
                  ) : (
                    formatNumber(row[key])
                  )}
                </TableCell>
              ))}
              {money.map(([key]) => (
                <TableCell key={key}>
                  <Amount value={row[key]} />
                </TableCell>
              ))}
              <TableCell colSpan={2}>—</TableCell>
            </TableRow>
          ))}
        </TableBody>
        <TableFooter>
          <TableRow className="whitespace-nowrap">
            <TableHead scope="row" colSpan={4}>
              Session totals
            </TableHead>
            {movements.map(([key]) => (
              <TableCell key={key}>{formatNumber(totals[key])}</TableCell>
            ))}
            {money.map(([key]) => (
              <TableCell key={key}>
                <Amount value={totals[key]} />
              </TableCell>
            ))}
            <TableCell>
              <Amount value={totals.static_plan_profit} />
            </TableCell>
            <TableCell>{formatPct(totals.sell_through_to_date)}</TableCell>
          </TableRow>
        </TableFooter>
      </Table>
    </Card>
  );
}
