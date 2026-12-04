import { PlanMetadata } from '@/components/plan/plan-metadata';
import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { useMe, usePermission } from '@/api/identity-hooks';
import { needsTokenSignIn, useIdentity } from '@/api/identity';
import { usePlan } from '@/api/hooks';
import {
  cachedPlanMissing,
  useMissingPlan,
  useSelectedPlan,
} from '@/api/planning-store';
import { useDraftOrders, useOrder, useOrders } from '@/api/order-hooks';
import type { OrderState } from '@/api/types';
import { planLabel, usePlanLibrary } from '@/lib/plan-library';
import { formatNumber } from '@/lib/format';
import { PageHeader } from '@/components/layout/page-header';
import { OrderDetail } from '@/components/orders/order-detail';
import {
  orderStateLabels,
  orderStateVariants,
  orderTimestamp,
} from '@/components/orders/order-labels';
import { Amount } from '@/components/ui/amount';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorCard } from '@/components/ui/error-card';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { QueryState } from '@/components/ui/query-state';
import { ResponsiveDetail } from '@/components/ui/responsive-detail';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';

export default function Orders() {
  const { order } = useSearch({ from: '/app/orders' });
  const selected = useSelectedPlan();
  const plan = selected.missing ? undefined : selected.id;
  const canDraftPlan = Boolean(
    plan && selected.query.data && !selected.query.error,
  );
  const expiredLines = selected.query.data?.lines.some(
    (line) => line.deadline_status === 'expired',
  );
  const expiredReason =
    'The selected plan contains expired quotes. Run optimization to replan before creating drafts.';
  const cache = useQueryClient();
  const navigate = useNavigate({ from: '/app/orders' });
  const [selectedFilter, setSelectedFilter] = useState<string>();
  const [state, setState] = useState<OrderState | ''>('');
  const library = usePlanLibrary((store) => store.entries);
  const filter = useRef<HTMLSelectElement>(null);
  const opener = useRef<HTMLAnchorElement>(null);
  const { data: me } = useMe();
  const signIn = useIdentity(needsTokenSignIn);
  const draftPermission = usePermission('order:draft');
  const filterId = selectedFilter || undefined;
  const filterPlan = usePlan(filterId);
  const filterMissing = useMissingPlan(filterId, filterPlan.error);
  const planFilter = filterMissing ? '' : (selectedFilter ?? plan ?? '');
  const list = useOrders({
    plan_id: planFilter || undefined,
    state: state || undefined,
  });
  const detail = useOrder(order);
  const create = useDraftOrders();
  const close = () =>
    void navigate({
      search: (search) => ({ ...search, order: undefined }),
      replace: true,
    });
  const restoreFocus = () => {
    if (opener.current?.isConnected) opener.current.focus();
    else filter.current?.focus();
  };
  const knownPlans = new Map<string, string>();
  const nameFor = (id: string, loaded?: typeof selected.query.data) =>
    planLabel(
      id,
      library.find((entry) => entry.id === id),
      loaded,
    );
  if (plan)
    knownPlans.set(plan, nameFor(plan, selected.query.data) + ' · Active');
  for (const entry of library)
    if (!knownPlans.has(entry.id) && !cachedPlanMissing(cache, entry.id))
      knownPlans.set(entry.id, planLabel(entry.id, entry));
  for (const item of list.data?.items ?? [])
    if (
      !knownPlans.has(item.plan_id) &&
      !cachedPlanMissing(cache, item.plan_id)
    )
      knownPlans.set(item.plan_id, nameFor(item.plan_id));
  if (planFilter && !knownPlans.has(planFilter))
    knownPlans.set(planFilter, nameFor(planFilter, filterPlan.data));
  const draftDisabled =
    !canDraftPlan ||
    Boolean(expiredLines) ||
    !draftPermission.allowed ||
    create.isPending;
  const createDrafts = () => {
    if (!plan || draftDisabled) return;
    create.mutate(plan, {
      onSuccess: () => {
        setSelectedFilter(undefined);
        setState('');
      },
    });
  };

  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Execute / Procurement"
        title="Procurement orders"
        metadata={
          <PlanMetadata
            id={planFilter || undefined}
            plan={
              planFilter === plan
                ? selected.query.data
                : planFilter
                  ? filterPlan.data
                  : undefined
            }
            active={Boolean(planFilter) && planFilter === plan}
          />
        }
        description="Turn a saved plan into supplier drafts, then track submission and approval."
        actions={
          <Button
            onClick={createDrafts}
            disabled={draftDisabled}
            aria-describedby={expiredLines ? 'expired-draft-reason' : undefined}
            title={
              draftPermission.reason ??
              (expiredLines ? expiredReason : undefined) ??
              (!plan ? 'Select a saved plan first.' : undefined)
            }
          >
            {create.isPending
              ? 'Creating drafts…'
              : 'Create drafts from selected plan'}
          </Button>
        }
      />
      {expiredLines && (
        <p id="expired-draft-reason" className="text-sm text-destructive">
          {expiredReason}
        </p>
      )}
      {draftPermission.reason && (
        <PermissionNotice reason={draftPermission.reason} />
      )}
      {!plan && (
        <p className="text-sm text-subtle">
          Select a saved plan in Command Center or the page switcher to create
          drafts.
        </p>
      )}
      {create.error && plan && create.variables === plan && (
        <ErrorCard
          error={create.error}
          retry={createDrafts}
          retryLabel="Retry creating drafts"
        />
      )}
      {create.data && create.variables === plan && (
        <p role="status" className="text-sm text-success">
          Created {formatNumber(create.data.items.length)} supplier{' '}
          {create.data.items.length === 1 ? 'draft' : 'drafts'}.
        </p>
      )}
      <div className="flex min-w-0 flex-wrap gap-3">
        <label className="grid max-w-full min-w-0 gap-1 text-sm font-medium">
          Plan filter
          <select
            ref={filter}
            value={planFilter}
            onChange={(event) => setSelectedFilter(event.target.value)}
            className="h-10 max-w-64 min-w-0 rounded-md border border-input bg-linen px-3 text-sm"
          >
            <option value="">All plans</option>
            {[...knownPlans].map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="grid min-w-0 gap-1 text-sm font-medium">
          Order state
          <select
            value={state}
            onChange={(event) => {
              const value = event.target.value;
              setState(
                (Object.keys(orderStateLabels) as OrderState[]).find(
                  (option) => option === value,
                ) ?? '',
              );
            }}
            className="h-10 min-w-0 rounded-md border border-input bg-linen px-3 text-sm"
          >
            <option value="">All states</option>
            {Object.entries(orderStateLabels).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Card appearance="section" className="space-y-3">
          <h2 className="text-lg font-semibold">Orders</h2>
          {me && (
            <p className="text-sm text-subtle">
              Approval threshold <Amount value={me.approval_threshold_inr} />
            </p>
          )}
          {signIn ? (
            <EmptyState
              title="Sign in to view procurement orders"
              description="Use the account menu to sign in with your workspace access token."
            />
          ) : list.error || !list.data ? (
            <QueryState
              error={list.error}
              label="procurement orders"
              retry={() => void list.refetch()}
            />
          ) : list.data.items.length ? (
            <Table aria-label="Procurement orders">
              <TableHeader>
                <TableRow>
                  {[
                    'Supplier',
                    'Lines',
                    'Total (INR)',
                    'State',
                    'Requires approval',
                    'Created by',
                    'Updated',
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
                {list.data.items.map((item) => (
                  <TableRow
                    key={item.order_id}
                    data-state={
                      order === item.order_id ? 'selected' : undefined
                    }
                  >
                    <TableHead scope="row" className="min-w-36">
                      <Link
                        to="/app/orders"
                        search={(search) => ({
                          ...search,
                          order: item.order_id,
                        })}
                        aria-current={
                          order === item.order_id ? 'true' : undefined
                        }
                        onClick={(event) => {
                          opener.current = event.currentTarget;
                        }}
                        className="text-info underline underline-offset-4"
                      >
                        {item.supplier_name}
                      </Link>
                      <p className="mt-1 text-xs break-all text-subtle">
                        {item.order_id}
                      </p>
                    </TableHead>
                    <TableCell>{formatNumber(item.lines.length)}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      <Amount value={item.total_inr} />
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <Badge variant={orderStateVariants[item.state]}>
                        {orderStateLabels[item.state]}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      {item.requires_approval ? 'Yes' : 'No'}
                    </TableCell>
                    <TableCell>{item.created_by}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      <time dateTime={item.updated_at}>
                        {orderTimestamp(item.updated_at)}
                      </time>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState
              title="No orders match these filters"
              description="Change the plan or state filter, or create drafts from the selected plan."
            />
          )}
        </Card>
        <ResponsiveDetail
          open={Boolean(order) && !signIn}
          label="Order detail"
          title={detail.data?.supplier_name ?? 'Procurement order'}
          description={order}
          closeLabel="Close procurement order"
          empty={
            signIn
              ? 'Sign in to view order details.'
              : 'Choose an order to review its lines, terms and approval status.'
          }
          onClose={close}
          restoreFocus={restoreFocus}
          mobileWidth="w-[min(44rem,calc(100vw-1rem))]"
        >
          {detail.data && !detail.error ? (
            <OrderDetail order={detail.data} />
          ) : (
            <QueryState
              error={detail.error}
              label="procurement order"
              retry={() => void detail.refetch()}
            />
          )}
        </ResponsiveDetail>
      </div>
    </div>
  );
}
