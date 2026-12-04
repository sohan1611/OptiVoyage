import { planLabel, usePlanLibrary } from '@/lib/plan-library';
import { OrderDeadline } from '@/components/ui/order-deadline';
import { useState } from 'react';
import { format, parseISO } from 'date-fns';
import { ApiError } from '@/api/client';
import { usePermission } from '@/api/identity-hooks';
import { useIdentity } from '@/api/identity';
import { useOrderTransition } from '@/api/order-hooks';
import type { OrderAction, PurchaseOrder } from '@/api/types';
import { OrderAudit } from './order-audit';
import {
  orderActionLabels,
  orderStateLabels,
  orderStateVariants,
  orderTimestamp,
} from './order-labels';
import { Amount } from '@/components/ui/amount';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { PermissionNotice } from '@/components/ui/permission-notice';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatNumber, formatPct } from '@/lib/format';

const shortDate = (value: string) => format(parseISO(value), 'dd MMM yyyy');

function OrderActions({ order }: { order: PurchaseOrder }) {
  const draft = usePermission('order:draft');
  const approval = usePermission('order:approve');
  const mutation = useOrderTransition(order.order_id);
  const [note, setNote] = useState('');
  const [reasonError, setReasonError] = useState(false);
  const expired = order.lines.some(
    (line) => line.deadline_status === 'expired',
  );
  const expiryReason =
    'This draft includes expired quotes. Replan before placing the order.';
  const pending = order.state === 'pending_approval';
  if (order.state !== 'draft' && !pending) return null;
  const act = (action: OrderAction) => {
    if (
      !(action === 'approve' || action === 'reject'
        ? approval.allowed
        : draft.allowed) ||
      mutation.isPending ||
      (expired && (action === 'submit' || action === 'approve'))
    )
      return;
    const reason = note.trim();
    if (action === 'reject' && !reason) {
      mutation.reset();
      setReasonError(true);
      return;
    }
    setReasonError(false);
    mutation.mutate({ action, version: order.version, note: reason });
  };
  const button = (action: OrderAction, allowed: boolean, reason?: string) => (
    <Button
      type="button"
      variant={
        action === 'cancel' || action === 'reject' ? 'outline' : 'default'
      }
      disabled={!allowed || mutation.isPending}
      title={reason}
      onClick={() => act(action)}
    >
      {orderActionLabels[action]}
    </Button>
  );
  const error = mutation.error;
  return (
    <section aria-label="Order actions" className="space-y-3 border-t pt-4">
      <h3 className="font-semibold">Order actions</h3>
      <PermissionNotice reason={draft.reason} />
      {pending && <PermissionNotice reason={approval.reason} />}
      {(draft.allowed || (pending && approval.allowed)) && (
        <div className="space-y-2">
          <Label htmlFor="order-note">
            Decision note{' '}
            {pending && approval.allowed
              ? '(required to reject)'
              : '(optional)'}
          </Label>
          <textarea
            id="order-note"
            className="min-h-20 w-full min-w-0 rounded-md border bg-card px-3 py-2 text-sm"
            value={note}
            maxLength={1000}
            aria-invalid={reasonError}
            aria-describedby={reasonError ? 'order-reason-error' : undefined}
            onChange={(event) => {
              setNote(event.target.value);
              if (reasonError && event.target.value.trim())
                setReasonError(false);
            }}
          />
          {reasonError && (
            <p
              id="order-reason-error"
              role="alert"
              className="text-sm text-destructive"
            >
              Give a reason for rejecting the order.
            </p>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {pending ? (
          <>
            {button(
              'approve',
              approval.allowed && !expired,
              approval.reason ?? (expired ? expiryReason : undefined),
            )}
            {button('reject', approval.allowed, approval.reason)}
          </>
        ) : (
          button(
            'submit',
            draft.allowed && !expired,
            draft.reason ?? (expired ? expiryReason : undefined),
          )
        )}
        {button('cancel', draft.allowed, draft.reason)}
      </div>
      {expired && <p className="text-sm text-destructive">{expiryReason}</p>}
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-destructive/30 px-3 py-2 text-sm"
        >
          {error instanceof ApiError && (
            <p className="font-semibold">{error.title}</p>
          )}
          <p>{error.message}</p>
        </div>
      )}
    </section>
  );
}

export function OrderDetail({ order }: { order: PurchaseOrder }) {
  const entry = usePlanLibrary((state) =>
    state.entries.find((item) => item.id === order.plan_id),
  );
  const revision = useIdentity((state) => state.revision);
  return (
    <div className="min-w-0 space-y-5">
      <p className="rounded-md bg-parchment p-3 text-sm text-ink">
        {order.supplier_submission}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={orderStateVariants[order.state]}>
          {orderStateLabels[order.state]}
        </Badge>
        {order.requires_approval && (
          <Badge variant="warning">Requires approval</Badge>
        )}
        <span className="font-semibold">
          Total <Amount value={order.total_inr} />
        </span>
      </div>
      <dl className="grid grid-cols-2 gap-3 text-sm">
        {[
          ['Source plan', planLabel(order.plan_id, entry)],
          ['Created by', order.created_by],
          ['Created', orderTimestamp(order.created_at)],
          ['Updated', orderTimestamp(order.updated_at)],
          ['Submitted by', order.submitted_by],
          ['Decided by', order.decided_by],
        ].map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-subtle">{label}</dt>
            <dd className="wrap-anywhere">{value ?? '—'}</dd>
          </div>
        ))}
      </dl>
      <section className="space-y-2" aria-label="Order lines">
        <h3 className="font-semibold">Order lines</h3>
        <Table aria-label="Procurement order lines">
          <TableHeader>
            <TableRow>
              {[
                'Product',
                'Travel week',
                'Quantity',
                'Unit cost',
                'Line total',
                'Order by',
              ].map((label) => (
                <TableHead
                  key={label}
                  scope="col"
                  className="whitespace-nowrap"
                >
                  {label}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {order.lines.map((line) => (
              <TableRow key={line.line_id}>
                <TableHead scope="row" className="min-w-36">
                  {line.product_name}
                </TableHead>
                <TableCell className="whitespace-nowrap">
                  {shortDate(line.travel_week)}
                </TableCell>
                <TableCell>{formatNumber(line.quantity)}</TableCell>
                <TableCell>
                  <Amount value={line.unit_cost} />
                </TableCell>
                <TableCell>
                  <Amount value={line.line_total} />
                </TableCell>
                <TableCell className="whitespace-nowrap">
                  <OrderDeadline
                    date={line.order_deadline}
                    status={line.deadline_status}
                  />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </section>
      <section className="space-y-3 border-t pt-4" aria-label="Supplier terms">
        <h3 className="font-semibold">Supplier terms</h3>
        <dl className="grid grid-cols-2 gap-3 text-sm">
          <div>
            <dt className="text-subtle">Payment terms</dt>
            <dd>{order.payment_terms ?? '—'}</dd>
          </div>
          <div>
            <dt className="text-subtle">Release window (days)</dt>
            <dd>
              {order.release_days == null
                ? '—'
                : formatNumber(order.release_days)}
            </dd>
          </div>
          <div>
            <dt className="text-subtle">Refund share</dt>
            <dd>{formatPct(order.refund_share)}</dd>
          </div>
          <div>
            <dt className="text-subtle">Approval threshold</dt>
            <dd>
              <Amount value={order.approval_threshold_inr} />
            </dd>
          </div>
        </dl>
        {order.not_modeled.length > 0 && (
          <div>
            <h4 className="text-sm font-medium">Not modelled</h4>
            <ul className="list-disc space-y-1 pl-5 text-sm text-subtle">
              {order.not_modeled.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        )}
      </section>
      {order.decision_note && (
        <section className="border-t pt-4">
          <h3 className="font-editorial text-2xl">Recorded decision note</h3>
          <p className="mt-1 text-sm wrap-anywhere whitespace-pre-wrap">
            {order.decision_note}
          </p>
        </section>
      )}
      <OrderActions key={order.order_id + ':' + revision} order={order} />
      <OrderAudit orderId={order.order_id} />
    </div>
  );
}
