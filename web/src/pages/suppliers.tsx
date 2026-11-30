import { useRef, useState } from 'react';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { useDestinations } from '@/api/hooks';
import { useSupplier, useSuppliers } from '@/api/supplier-hooks';
import type { ProductKind, SupplierScorecard } from '@/api/types';
import { PageHeader } from '@/components/layout/page-header';
import { availableUnits, kindLabel } from '@/components/suppliers/labels';
import { SupplierScorecardDetails } from '@/components/suppliers/scorecard';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatNumber, formatPct } from '@/lib/format';

const columns = [
  { title: 'Supplier', value: (row: SupplierScorecard) => row.name },
  {
    title: 'Open offers',
    value: (row: SupplierScorecard) => row.open_offer_count,
  },
  {
    title: 'Median discount',
    value: (row: SupplierScorecard) => row.median_discount,
  },
  {
    title: 'Share of plan spend',
    value: (row: SupplierScorecard) => row.plan_exposure?.spend_share,
  },
  {
    title: 'Plan lines',
    value: (row: SupplierScorecard) => row.plan_exposure?.line_count,
  },
] as const;

const selectStyle =
  'h-10 min-w-0 w-full rounded-md border bg-card px-3 text-sm';
const kinds = ['hotel_room', 'flight_block'] as const;

export default function Suppliers() {
  const { supplier, plan } = useSearch({ from: '/app/suppliers' });
  const navigate = useNavigate({ from: '/app/suppliers' });
  const [destination, setDestination] = useState('');
  const [kind, setKind] = useState<ProductKind | ''>('');
  const [sort, setSort] = useState({ column: 'Supplier', ascending: true });
  const filter = useRef<HTMLSelectElement>(null);
  const opener = useRef<HTMLAnchorElement>(null);
  const destinations = useDestinations();
  const list = useSuppliers({
    destination_id: destination || undefined,
    kind: kind || undefined,
    plan_id: plan,
  });
  const detail = useSupplier(supplier, plan);
  const value = columns.find((column) => column.title === sort.column)!.value;
  const rows = (list.data ?? []).toSorted((a, b) => {
    const left = value(a);
    const right = value(b);
    if (left == null) return right == null ? a.name.localeCompare(b.name) : 1;
    if (right == null) return -1;
    const order =
      typeof left === 'number' && typeof right === 'number'
        ? left - right
        : String(left).localeCompare(String(right));
    return (sort.ascending ? order : -order) || a.name.localeCompare(b.name);
  });
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Discover / Compare suppliers"
        title="Suppliers"
        description="Review open inventory, commercial terms, and supplier concentration in the selected plan."
      />
      <Card className="min-w-0 space-y-4 p-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="grid gap-2 text-sm font-medium">
            Destination
            <select
              ref={filter}
              className={selectStyle}
              value={destination}
              onChange={(event) => setDestination(event.target.value)}
            >
              <option value="">All destinations</option>
              {destinations.data?.items.map(({ destination_id, name }) => (
                <option key={destination_id} value={destination_id}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-2 text-sm font-medium">
            Inventory kind
            <select
              className={selectStyle}
              value={kind}
              onChange={(event) =>
                setKind(
                  kinds.find((option) => option === event.target.value) ?? '',
                )
              }
            >
              <option value="">All kinds</option>
              {kinds.map((kind) => (
                <option key={kind} value={kind}>
                  {kindLabel(kind)}
                </option>
              ))}
            </select>
          </label>
        </div>
        {destinations.error && (
          <QueryState
            label="destinations"
            height={100}
            error={destinations.error}
            retry={() => void destinations.refetch()}
          />
        )}
        <p className="text-sm text-subtle">
          {plan
            ? 'Spend share and line count are measured against the full selected plan.'
            : 'Select a saved plan in Command Center to see supplier spend share and line counts.'}
        </p>
        {list.error || !list.data ? (
          <QueryState
            label="suppliers"
            error={list.error}
            retry={() => void list.refetch()}
          />
        ) : !rows.length ? (
          <EmptyState
            title="No suppliers match these filters"
            description="Change the destination or inventory kind to see other scorecards."
          />
        ) : (
          <Table aria-label="Supplier scorecards">
            <TableHeader>
              <TableRow>
                {columns.map(({ title }) => (
                  <TableHead
                    key={title}
                    scope="col"
                    aria-sort={
                      sort.column === title
                        ? sort.ascending
                          ? 'ascending'
                          : 'descending'
                        : 'none'
                    }
                    className="whitespace-nowrap"
                  >
                    <button
                      type="button"
                      className="py-3"
                      onClick={() =>
                        setSort({
                          column: title,
                          ascending: sort.column !== title || !sort.ascending,
                        })
                      }
                    >
                      {title}
                      <span className="ml-1" aria-hidden="true">
                        {sort.column !== title
                          ? '↕'
                          : sort.ascending
                            ? '↑'
                            : '↓'}
                      </span>
                    </button>
                  </TableHead>
                ))}
                <TableHead scope="col">Available inventory</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.supplier_id}>
                  <TableHead scope="row" className="min-w-36">
                    <Link
                      to="/app/suppliers"
                      search={{ supplier: row.supplier_id }}
                      onClick={(event) => {
                        opener.current = event.currentTarget;
                      }}
                      className="text-info underline underline-offset-4"
                    >
                      {row.name}
                    </Link>
                  </TableHead>
                  <TableCell>{formatNumber(row.open_offer_count)}</TableCell>
                  <TableCell>
                    {row.median_discount == null
                      ? (row.discount_reason ?? '—')
                      : formatPct(row.median_discount)}
                  </TableCell>
                  <TableCell className="min-w-28">
                    {row.plan_exposure?.spend_share == null
                      ? plan
                        ? (row.plan_exposure?.spend_share_reason ??
                          row.plan_exposure_reason ??
                          '—')
                        : '—'
                      : formatPct(row.plan_exposure.spend_share)}
                  </TableCell>
                  <TableCell>
                    {row.plan_exposure
                      ? formatNumber(row.plan_exposure.line_count)
                      : '—'}
                  </TableCell>
                  <TableCell className="min-w-36">
                    {availableUnits(row.available_units) ||
                      row.offer_statistics_reason ||
                      '—'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
      <Sheet
        open={Boolean(supplier)}
        onOpenChange={(open) => {
          if (!open)
            void navigate({
              search: (search) => ({ ...search, supplier: undefined }),
              replace: true,
            });
        }}
      >
        <SheetContent
          className="w-[min(30rem,calc(100vw-2rem))]"
          closeLabel="Close supplier scorecard"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (opener.current?.isConnected) opener.current.focus();
            else filter.current?.focus();
          }}
        >
          <SheetHeader>
            <SheetTitle>{detail.data?.name ?? 'Supplier scorecard'}</SheetTitle>
            <SheetDescription>
              Open offers, recorded terms and exposure in the selected plan.
            </SheetDescription>
          </SheetHeader>
          {detail.data ? (
            <SupplierScorecardDetails
              supplier={detail.data}
              destinations={destinations.data?.items ?? []}
            />
          ) : (
            <div className="px-6 pb-6">
              <QueryState
                label="supplier scorecard"
                error={detail.error}
                retry={() => void detail.refetch()}
              />
            </div>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}
