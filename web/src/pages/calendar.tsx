import { PlanMetadata } from '@/components/plan/plan-metadata';
import { format, parseISO } from 'date-fns';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { useDestinations } from '@/api/hooks';
import { useSelectedPlan, useSelectedPlanRecovery } from '@/api/planning-store';
import { useProcurementCalendar } from '@/api/procurement-hooks';
import { useSuppliers } from '@/api/supplier-hooks';
import { CalendarViews } from '@/components/calendar/calendar-views';
import { calendarKinds, monday } from '@/components/calendar/search';
import { PageHeader } from '@/components/layout/page-header';
import { SavedPlanSelect } from '@/components/plan/saved-plan-select';
import { QueryState } from '@/components/ui/query-state';
import type { CalendarKind, CalendarParams } from '@/api/types';

const selectStyle =
  'h-10 min-w-0 w-full rounded-md border border-input bg-linen px-3';
const kinds = Object.entries(calendarKinds) as [CalendarKind, string][];

export default function Calendar() {
  const search = useSearch({ from: '/app/calendar' });
  const navigate = useNavigate({ from: '/app/calendar' });
  const selected = useSelectedPlan();
  const planId = selected.missing ? undefined : selected.id;
  const planPending = Boolean(planId && !selected.query.data);
  const params: CalendarParams = {
    plan_id: planId,
    destination_id: search.destination_id,
    supplier_id: search.supplier_id,
    from: search.from,
    to: search.to,
    kinds: search.kinds,
  };
  const invalidRange = Boolean(
    params.from && params.to && params.from > params.to,
  );
  const calendar = useProcurementCalendar(
    params,
    !invalidRange && !planPending && !selected.missing,
  );
  const recovering = useSelectedPlanRecovery(planId, calendar.error);
  const data = recovering || selected.missing ? undefined : calendar.data;
  const error =
    recovering || selected.missing
      ? null
      : (selected.query.error ?? calendar.error);
  const destinations = useDestinations();
  const suppliers = useSuppliers({ destination_id: search.destination_id });
  const update = (patch: Partial<typeof search>) =>
    void navigate({ search: (previous) => ({ ...previous, ...patch }) });
  const changeKind = (kind: CalendarKind, checked: boolean) => {
    const active = search.kinds ?? kinds.map(([value]) => value);
    const next = checked
      ? [...active, kind]
      : active.filter((value) => value !== kind);
    update({ kinds: next.length === kinds.length ? undefined : next });
  };
  const retry = () => {
    if (planId && (planPending || selected.query.error))
      void selected.query.refetch();
    else void calendar.refetch();
  };
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Execute / Track deadlines"
        title="Procurement calendar"
        metadata={
          <PlanMetadata
            id={planId}
            plan={planId ? selected.query.data : undefined}
          />
        }
        description="Review purchase windows, quote expiries and weekly demand for the selected inventory."
        actions={
          data && (
            <div className="text-sm text-subtle">
              <p>
                <time dateTime={data.as_of}>
                  As of {format(parseISO(data.as_of), 'dd MMM yyyy')}
                </time>
              </p>
              <p>Timezone {data.timezone}</p>
            </div>
          )
        }
      />

      <div
        aria-label="Calendar filters"
        role="group"
        className="grid min-w-0 gap-4 sm:grid-cols-2 xl:grid-cols-5"
      >
        <SavedPlanSelect
          value={recovering ? undefined : planId}
          emptyLabel="Dataset calendar"
          onChange={(plan) => update({ plan })}
        />
        <label className="grid min-w-0 gap-2 text-sm font-medium">
          Destination
          <select
            className={selectStyle}
            value={search.destination_id ?? ''}
            onChange={(event) =>
              update({
                destination_id: event.target.value || undefined,
                supplier_id: undefined,
              })
            }
          >
            <option value="">All destinations</option>
            {search.destination_id &&
              !destinations.data?.items.some(
                ({ destination_id }) =>
                  destination_id === search.destination_id,
              ) && (
                <option value={search.destination_id}>
                  {search.destination_id}
                </option>
              )}
            {destinations.data?.items.map(({ destination_id, name }) => (
              <option key={destination_id} value={destination_id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label className="grid min-w-0 gap-2 text-sm font-medium">
          Supplier
          <select
            className={selectStyle}
            value={search.supplier_id ?? ''}
            onChange={(event) =>
              update({ supplier_id: event.target.value || undefined })
            }
          >
            <option value="">All suppliers</option>
            {search.supplier_id &&
              !suppliers.data?.some(
                ({ supplier_id }) => supplier_id === search.supplier_id,
              ) && (
                <option value={search.supplier_id}>{search.supplier_id}</option>
              )}
            {suppliers.data?.map(({ supplier_id, name }) => (
              <option key={supplier_id} value={supplier_id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label className="grid min-w-0 gap-2 text-sm font-medium">
          From week
          <input
            type="date"
            className={selectStyle}
            value={params.from ?? data?.from ?? ''}
            onChange={(event) => update({ from: monday(event.target.value) })}
          />
        </label>
        <label className="grid min-w-0 gap-2 text-sm font-medium">
          To week
          <input
            type="date"
            className={selectStyle}
            value={params.to ?? data?.to ?? ''}
            onChange={(event) => update({ to: monday(event.target.value) })}
          />
        </label>
      </div>

      <fieldset className="min-w-0">
        <legend className="mb-2 text-sm font-medium">Item kinds</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {kinds.map(([kind, label]) => (
            <label key={kind} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={search.kinds ? search.kinds.includes(kind) : true}
                disabled={
                  search.kinds?.length === 1 && search.kinds.includes(kind)
                }
                onChange={(event) => changeKind(kind, event.target.checked)}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <p className="text-xs text-subtle">
        Date bounds snap back to the Monday of their ISO week. Both weeks are
        included.
      </p>
      {(destinations.error || suppliers.error) && (
        <QueryState
          label="calendar filters"
          error={destinations.error ?? suppliers.error}
          retry={() => {
            if (destinations.error) void destinations.refetch();
            if (suppliers.error) void suppliers.refetch();
          }}
          height={0}
        />
      )}

      {invalidRange ? (
        <p role="alert" className="border-t pt-4 text-sm text-destructive">
          From week must be on or before To week.
        </p>
      ) : error || !data ? (
        <QueryState label="procurement calendar" error={error} retry={retry} />
      ) : (
        <>
          {data.truncated && (
            <p role="status" className="border-y py-3 text-sm text-warning">
              Some calendar items are omitted. Narrow the date range or choose a
              destination, supplier or item kind.
            </p>
          )}
          <CalendarViews calendar={data} />
        </>
      )}
    </div>
  );
}
