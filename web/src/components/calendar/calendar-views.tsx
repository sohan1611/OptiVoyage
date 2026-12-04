import { OrderDeadline } from '@/components/ui/order-deadline';
import { useId } from 'react';
import { format, parseISO } from 'date-fns';
import { Link } from '@tanstack/react-router';
import {
  AlarmClock,
  ChartLine,
  CircleX,
  Clock,
  TriangleAlert,
} from 'lucide-react';
import type { CalendarItem, ProcurementCalendar } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { formatNumber } from '@/lib/format';
import { calendarKinds } from './search';

const statuses = {
  expired: { label: 'Expired', icon: CircleX, variant: 'destructive' },
  stale: { label: 'Stale', icon: TriangleAlert, variant: 'warning' },
  due_soon: { label: 'Due soon', icon: AlarmClock, variant: 'warning' },
  upcoming: { label: 'Upcoming', icon: Clock, variant: 'outline' },
  projected: { label: 'Projected', icon: ChartLine, variant: 'outline' },
} as const;

function CalendarStatus({ status }: { status: keyof typeof statuses }) {
  const { label, icon: Icon, variant } = statuses[status];
  return (
    <Badge variant={variant}>
      <Icon className="size-3" aria-hidden="true" />
      {label}
    </Badge>
  );
}

const shortDate = (date: string) => format(parseISO(date), 'dd MMM yyyy');
const needsAttention = ({ status, deadline_status }: CalendarItem) =>
  (deadline_status ?? status) === 'expired' || status === 'stale';

function WeekGrid({
  weeks,
  items,
}: Pick<ProcurementCalendar, 'weeks' | 'items'>) {
  const max = weeks.reduce(
    (largest, week) => Math.max(largest, week.demand_index ?? 0),
    1,
  );
  const counts = new Map<string, Map<CalendarItem['kind'], number>>();
  for (const { week, kind } of items) {
    const row = counts.get(week) ?? new Map<CalendarItem['kind'], number>();
    row.set(kind, (row.get(kind) ?? 0) + 1);
    counts.set(week, row);
  }
  return (
    <Table aria-label="Procurement weeks">
      <TableHeader>
        <TableRow>
          <TableHead scope="col">ISO week</TableHead>
          <TableHead scope="col">Milestones</TableHead>
          <TableHead scope="col">Demand index</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {weeks.map(({ week, demand_index: demand }) => {
          const kinds = counts.get(week);
          return (
            <TableRow key={week}>
              <TableHead scope="row" className="whitespace-nowrap">
                <time dateTime={week}>{shortDate(week)}</time>
              </TableHead>
              <TableCell>
                {kinds?.size ? (
                  <ul
                    aria-label="Milestones by kind"
                    className="flex flex-wrap gap-1.5"
                  >
                    {[...kinds].map(([kind, count]) => (
                      <li key={kind}>
                        <Badge
                          variant={
                            kind === 'demand_peak' ? 'secondary' : 'outline'
                          }
                        >
                          {calendarKinds[kind]} {formatNumber(count)}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <span className="text-subtle">No milestones</span>
                )}
              </TableCell>
              <TableCell className="min-w-24">
                {demand == null ? (
                  '—'
                ) : (
                  <div>
                    <span className="whitespace-nowrap">
                      {formatNumber(demand)}{' '}
                      <span className="text-subtle">units</span>
                    </span>
                    <div
                      aria-hidden="true"
                      className="mt-1.5 h-1 w-full max-w-32 overflow-hidden rounded-full bg-secondary"
                    >
                      <div
                        className="h-full bg-chart-1"
                        style={{ width: (demand / max) * 100 + '%' }}
                      />
                    </div>
                  </div>
                )}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

function AgendaItem({ item }: { item: CalendarItem }) {
  const [path, query] = item.link.split('?');
  const quote = item.kind === 'quote_expiry' || item.kind === 'purchase_window';
  return (
    <li className="flex min-w-0 flex-wrap items-start justify-between gap-3 border-b py-3">
      <div className="min-w-0 flex-1 basis-48 space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-subtle">
          {quote || item.order_deadline ? (
            <OrderDeadline
              date={item.order_deadline}
              status={item.deadline_status}
            />
          ) : item.date ? (
            <time dateTime={item.date}>{shortDate(item.date)}</time>
          ) : (
            <span>Date not scheduled</span>
          )}
          <span>{calendarKinds[item.kind]}</span>
          {(!item.deadline_status || item.status === 'stale') && (
            <CalendarStatus status={item.status} />
          )}
          {item.basis === 'projected' &&
            String(item.status) !== 'projected' && (
              <CalendarStatus status="projected" />
            )}
        </div>
        <p className="font-medium wrap-anywhere">{item.title}</p>
        <p className="text-sm wrap-anywhere text-subtle">{item.detail}</p>
      </div>
      {path?.startsWith('/app/') && (
        <Button asChild variant="outline" size="sm">
          <Link
            to={path}
            search={Object.fromEntries(new URLSearchParams(query))}
            aria-label={'Open ' + item.title}
          >
            Open details
          </Link>
        </Button>
      )}
    </li>
  );
}

function Agenda({ calendar }: { calendar: ProcurementCalendar }) {
  const attentionTitle = useId();
  if (!calendar.items.length)
    return (
      <EmptyState
        title="No calendar items"
        description="Try a wider week range or fewer filters."
      />
    );
  const attention = calendar.items
    .filter(needsAttention)
    .sort(
      (a, b) =>
        Number((b.deadline_status ?? b.status) === 'expired') -
          Number((a.deadline_status ?? a.status) === 'expired') ||
        (a.order_deadline ?? a.date ?? a.week).localeCompare(
          b.order_deadline ?? b.date ?? b.week,
        ),
    );
  const groups = new Map<string, CalendarItem[]>();
  for (const item of calendar.items) {
    if (needsAttention(item)) continue;
    const group = groups.get(item.week) ?? [];
    group.push(item);
    groups.set(item.week, group);
  }
  return (
    <div className="space-y-5">
      {attention.length > 0 && (
        <section
          aria-labelledby={attentionTitle}
          className="border-t border-l-2 border-l-warning pt-3 pl-3"
        >
          <h3 id={attentionTitle} className="font-semibold">
            Needs attention
          </h3>
          <ul aria-label="Needs attention items">
            {attention.map((item) => (
              <AgendaItem key={item.id} item={item} />
            ))}
          </ul>
        </section>
      )}
      {[...groups]
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([week, items]) => (
          <section key={week} className="border-t pt-3">
            <h3 className="font-semibold">
              Week of <time dateTime={week}>{shortDate(week)}</time>
            </h3>
            <ul>
              {items.map((item) => (
                <AgendaItem key={item.id} item={item} />
              ))}
            </ul>
          </section>
        ))}
    </div>
  );
}

export function CalendarViews({ calendar }: { calendar: ProcurementCalendar }) {
  return (
    <Tabs defaultValue="weeks" className="min-w-0">
      <TabsList aria-label="Calendar view">
        <TabsTrigger value="weeks">Week grid</TabsTrigger>
        <TabsTrigger value="agenda">Agenda</TabsTrigger>
      </TabsList>
      <TabsContent value="weeks">
        {calendar.weeks.length ? (
          <WeekGrid weeks={calendar.weeks} items={calendar.items} />
        ) : (
          <EmptyState
            title="No calendar weeks"
            description="Try a wider week range."
          />
        )}
      </TabsContent>
      <TabsContent value="agenda">
        <Agenda calendar={calendar} />
      </TabsContent>
    </Tabs>
  );
}
