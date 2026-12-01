import { format, isValid, parseISO, startOfWeek } from 'date-fns';
import type { CalendarKind, CalendarParams } from '@/api/types';

export const calendarKinds = {
  purchase_window: 'Purchase window',
  quote_expiry: 'Quote expiry',
  release_deadline: 'Release deadline',
  markdown: 'Markdown',
  event: 'Market event',
  demand_peak: 'Demand peak',
} satisfies Record<CalendarKind, string>;

export function monday(value: unknown) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return;
  const date = parseISO(value);
  if (isValid(date))
    return format(startOfWeek(date, { weekStartsOn: 1 }), 'yyyy-MM-dd');
}

const filterId = (value: unknown) =>
  typeof value === 'string' ? value.trim() || undefined : undefined;

/** Keeps shareable calendar filters in their API form, using inclusive ISO weeks. */
export function calendarSearch(
  input: Record<string, unknown>,
): Omit<CalendarParams, 'plan_id'> {
  const requested = Array.isArray(input.kinds) ? input.kinds : [input.kinds];
  const kinds = (Object.keys(calendarKinds) as CalendarKind[]).filter((kind) =>
    requested.includes(kind),
  );
  return {
    destination_id: filterId(input.destination_id),
    supplier_id: filterId(input.supplier_id),
    from: monday(input.from),
    to: monday(input.to),
    kinds: kinds.length ? kinds : undefined,
  };
}
