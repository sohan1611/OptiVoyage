import { useRef, useState } from 'react';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { useDestinations } from '@/api/hooks';
import { useSelectedPlan } from '@/api/planning-store';
import { useSupplier, useSuppliers } from '@/api/supplier-hooks';
import type { ProductKind, SupplierScorecard } from '@/api/types';
import { PageHeader } from '@/components/layout/page-header';
import { availableUnits, kindLabel } from '@/components/suppliers/labels';
import { SupplierScorecardDetails } from '@/components/suppliers/scorecard';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import { ResponsiveDetail } from '@/components/ui/responsive-detail';
import { usePlanLibrary } from '@/lib/plan-library';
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
  'h-10 min-w-0 w-full rounded-md border border-input bg-linen px-3 text-sm';
const kinds = ['hotel_room', 'flight_block'] as const;

export default function Suppliers() {
  const { supplier } = useSearch({ from: '/app/suppliers' });
  const selected = useSelectedPlan();
  const plan = selected.missing ? undefined : selected.id;
  const exposurePlan =
    selected.query.data && !selected.query.error ? plan : undefined;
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
    plan_id: exposurePlan,
  });
  const detail = useSupplier(supplier, exposurePlan);
  const library = usePlanLibrary((store) => store.entries);
  const close = () =>
    void navigate({
      search: (search) => ({ ...search, supplier: undefined }),
      replace: true,
    });
  const restoreFocus = () => {
    if (opener.current?.isConnected) opener.current.focus();
    else filter.current?.focus();
  };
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
      <div className="space-y-4">
        <div className="grid max-w-4xl gap-3 sm:grid-cols-3">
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
          <label className="grid min-w-0 gap-2 text-sm font-medium">
            Selected plan
            <select
              className={selectStyle}
              value={plan ?? ''}
              onChange={(event) => {
                const id = event.target.value || undefined;
                void navigate({
                  search: (search) => ({ ...search, plan: id }),
                });
              }}
            >
              <option value="">No plan selected</option>
              {plan && !library.some((entry) => entry.id === plan) && (
                <option value={plan}>{plan}</option>
              )}
              {library.map(({ id, label }) => (
                <option key={id} value={id}>
                  {label || id}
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
      </div>
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Card appearance="section" className="space-y-3">
          <h2 className="text-lg font-semibold">Supplier scorecards</h2>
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
                      className="text-left"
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
                  <TableRow
                    key={row.supplier_id}
                    data-state={
                      supplier === row.supplier_id ? 'selected' : undefined
                    }
                  >
                    <TableHead scope="row" className="min-w-28">
                      <Link
                        to="/app/suppliers"
                        search={{ supplier: row.supplier_id }}
                        aria-current={
                          supplier === row.supplier_id ? 'true' : undefined
                        }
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
                    <TableCell className="min-w-28">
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
        <ResponsiveDetail
          open={Boolean(supplier)}
          label="Selected supplier"
          title={detail.data?.name ?? 'Supplier scorecard'}
          description="Open offers, recorded terms and exposure in the selected plan."
          closeLabel="Close supplier scorecard"
          empty="Choose a supplier to review inventory and recorded terms."
          onClose={close}
          restoreFocus={restoreFocus}
        >
          {detail.data ? (
            <SupplierScorecardDetails
              supplier={detail.data}
              destinations={destinations.data?.items ?? []}
            />
          ) : (
            <QueryState
              label="supplier scorecard"
              error={detail.error}
              retry={() => void detail.refetch()}
            />
          )}
        </ResponsiveDetail>
      </div>
    </div>
  );
}
