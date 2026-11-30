import { usePermission } from '@/api/identity-hooks';
import { useOrderAudit } from '@/api/order-hooks';
import { Badge } from '@/components/ui/badge';
import { QueryState } from '@/components/ui/query-state';
import { formatNumber } from '@/lib/format';
import { orderTimestamp } from './order-labels';

const actionNames: Record<string, string> = {
  draft: 'Draft created',
  submit: 'Submitted',
  approve: 'Approved',
  reject: 'Rejected',
  cancel: 'Canceled',
};

export function OrderAudit({ orderId }: { orderId: string }) {
  const { allowed, pending } = usePermission('audit:read');
  const audit = useOrderAudit(orderId, allowed);
  return (
    <section className="space-y-3 border-t pt-4" aria-label="Audit history">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="font-semibold">Audit history</h3>
        {allowed && audit.data && (
          <Badge variant={audit.data.verified ? 'success' : 'destructive'}>
            {audit.data.verified
              ? 'Chain verified'
              : 'Chain verification failed'}
          </Badge>
        )}
      </div>
      {pending ? (
        <p className="text-sm text-subtle">Checking audit access…</p>
      ) : !allowed ? (
        <p className="text-sm text-subtle">
          Approvers and admins can view the audit history.
        </p>
      ) : audit.error || !audit.data ? (
        <QueryState
          label="audit history"
          height={100}
          error={audit.error}
          retry={() => void audit.refetch()}
        />
      ) : (
        <>
          {audit.data.legacy_entries > 0 && (
            <p className="text-sm text-subtle">
              Legacy entries without hashes in the audit trail:{' '}
              {formatNumber(audit.data.legacy_entries)}.
            </p>
          )}
          {audit.data.items.length ? (
            <ol className="space-y-2">
              {audit.data.items.map((entry) => (
                <li
                  key={entry.id}
                  className="space-y-1 rounded-xl border p-3 text-sm"
                >
                  <p className="font-medium">
                    {actionNames[entry.action] ?? entry.action}
                  </p>
                  <p className="text-subtle">
                    <time dateTime={entry.at}>{orderTimestamp(entry.at)}</time>{' '}
                    · {entry.actor ?? 'Actor unavailable'}
                    {entry.role ? ' (' + entry.role + ')' : ''}
                  </p>
                  <details className="text-xs">
                    <summary className="cursor-pointer">Entry details</summary>
                    <dl className="mt-2 space-y-1">
                      <div>
                        <dt className="font-medium">Event</dt>
                        <dd>
                          {entry.entity} · {entry.entity_id}
                        </dd>
                      </div>
                      <div>
                        <dt className="font-medium">Hash</dt>
                        <dd className="font-mono break-all">
                          {entry.hash ?? 'Unavailable'}
                        </dd>
                      </div>
                    </dl>
                    <pre className="mt-2 max-w-full wrap-anywhere whitespace-pre-wrap text-subtle">
                      {JSON.stringify(entry.payload, null, 2)}
                    </pre>
                  </details>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm text-subtle">
              No audit events were returned for this order.
            </p>
          )}
        </>
      )}
    </section>
  );
}
