import { addDays, differenceInCalendarDays, format, parseISO } from 'date-fns';
import type { DeadlineStatus } from '@/api/types';

export const deadlineLabels: Record<DeadlineStatus, string> = {
  expired: 'Expired',
  due_today: 'Due today',
  due_this_week: 'Due this week',
  upcoming: 'Upcoming',
};

export function deadlineDate(date: string, withWeekday = false) {
  return format(
    parseISO(date),
    withWeekday ? 'EEEE dd MMM yyyy' : 'dd MMM yyyy',
  );
}

/** Derives the final day of the weekly quote window when only an expiry Monday is available. */
export function quoteDeadline(expiryMonday: string, asOf: string) {
  const deadline = addDays(parseISO(expiryMonday), 6);
  const days = differenceInCalendarDays(deadline, parseISO(asOf));
  const deadline_status: DeadlineStatus =
    days < 0
      ? 'expired'
      : days === 0
        ? 'due_today'
        : days <= 6
          ? 'due_this_week'
          : 'upcoming';
  return { order_deadline: format(deadline, 'yyyy-MM-dd'), deadline_status };
}

export function dueThisWeek(status: DeadlineStatus) {
  return status === 'due_today' || status === 'due_this_week';
}
