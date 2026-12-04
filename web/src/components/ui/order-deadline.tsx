import { AlarmClock, CircleX, Clock } from 'lucide-react';
import type { DeadlineStatus } from '@/api/types';
import { deadlineDate, deadlineLabels } from '@/lib/order-deadline';
import { Badge } from './badge';

const variants = {
  expired: { variant: 'destructive', icon: CircleX },
  due_today: { variant: 'warning', icon: AlarmClock },
  due_this_week: { variant: 'warning', icon: AlarmClock },
  upcoming: { variant: 'outline', icon: Clock },
} as const;

export function DeadlineBadge({ status }: { status: DeadlineStatus }) {
  const { variant, icon: Icon } = variants[status];
  return (
    <Badge variant={variant}>
      <Icon className="size-3" aria-hidden="true" />
      {deadlineLabels[status]}
    </Badge>
  );
}

export function OrderDeadline({
  date,
  status,
}: {
  date?: string | null;
  status?: DeadlineStatus | null;
}) {
  if (!date) return <span className="text-subtle">Unavailable</span>;
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <time className="whitespace-nowrap" dateTime={date}>
        {deadlineDate(date)}
      </time>
      {status && <DeadlineBadge status={status} />}
    </span>
  );
}
