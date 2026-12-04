import { TrendingUp } from 'lucide-react';
import { GlossaryLabel } from '@/components/ui/glossary';
import { expectedUnsoldCostLabel, tailLossLabel } from '@/lib/glossary';
import { Amount } from '@/components/ui/amount';
import { Link } from '@tanstack/react-router';
import { format, isValid, parseISO } from 'date-fns';
import type { PlanLine, PlanResponse } from '@/api/types';
import { buttonVariants } from '@/components/ui/button-variants';
import { Skeleton } from '@/components/ui/skeleton';
import { formatNumber, formatPct } from '@/lib/format';

import { constraintNames } from '@/components/plan/constraint-format';

const linkStyle = 'text-info underline-offset-4 hover:underline';
const inlineLinkStyle = 'text-info underline underline-offset-4';
const actionStyle = buttonVariants({ variant: 'outline', size: 'sm' });

function largestSupplier(lines: PlanLine[]) {
  const suppliers = new Map<string, { line: PlanLine; spend: number }>();
  for (const line of lines) {
    if (!Number.isFinite(line.spend)) return undefined;
    const previous = suppliers.get(line.supplier_id);
    suppliers.set(line.supplier_id, {
      line:
        previous && previous.line.spend >= line.spend ? previous.line : line,
      spend: (previous?.spend ?? 0) + line.spend,
    });
  }
  return [...suppliers.values()].sort((a, b) => b.spend - a.spend)[0];
}

function decision(plan: PlanResponse) {
  const dated = plan.lines.filter(
    (line) => line.buy_by && isValid(parseISO(line.buy_by)),
  );
  const deadline = dated.map((line) => line.buy_by).sort()[0];
  const due = deadline ? dated.filter((line) => line.buy_by === deadline) : [];
  const top = plan.lines
    .filter((line) => Number.isFinite(line.expected_profit))
    .sort((a, b) => b.expected_profit - a.expected_profit)
    .slice(0, 5);
  const { spend, cvar_95: cvar, expected_unsold_cost: unsold } = plan.metrics;
  const budget = plan.request.budget;
  const knownSpend = Number.isFinite(spend);
  const unused =
    knownSpend && Number.isFinite(budget) ? budget - spend : undefined;
  const destinations = plan.allocation.by_destination;
  const completeDestinationSpend = destinations.every((item) =>
    Number.isFinite(item.spend),
  );
  const destination =
    knownSpend && spend > 0 && completeDestinationSpend
      ? [...destinations].sort((a, b) => b.spend - a.spend)[0]
      : undefined;
  const supplier =
    knownSpend && spend > 0 ? largestSupplier(plan.lines) : undefined;
  return {
    deadline,
    due,
    top,
    spend,
    unused,
    cvar,
    unsold,
    destination,
    supplier,
    dueSpend: due.every((line) => Number.isFinite(line.spend))
      ? due.reduce((sum, line) => sum + line.spend, 0)
      : undefined,
  };
}

export function DecisionSummary({
  plan,
  loading,
}: {
  plan: PlanResponse | undefined;
  loading: boolean;
}) {
  const data = plan ? decision(plan) : undefined;
  const search = { plan: plan?.plan_id };
  const binding =
    plan?.constraints?.filter((constraint) => constraint.binding) ?? [];
  const singleDueLine = data?.due.length === 1 ? data.due[0] : undefined;
  return (
    <section aria-labelledby="decision-summary-title" className="min-w-0">
      <h2 id="decision-summary-title" className="mb-3 text-lg font-semibold">
        What to do next
      </h2>
      <div className="space-y-3 rounded-md border bg-parchment p-4 text-sm">
        {data ? (
          <>
            {data.deadline ? (
              <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-3">
                <div>
                  <h3 className="font-editorial text-2xl leading-tight">
                    {formatNumber(data.due.length)}{' '}
                    {data.due.length === 1 ? 'line' : 'lines'} must be bought by{' '}
                    <time dateTime={data.deadline}>
                      {format(parseISO(data.deadline), 'dd MMM yyyy')}
                    </time>
                  </h3>
                  <p className="mt-1 text-xs text-subtle">
                    Planned spend{' '}
                    {data.dueSpend === undefined ? (
                      'unavailable'
                    ) : (
                      <Amount value={data.dueSpend} />
                    )}
                  </p>
                </div>
                <Link
                  to="/app/command-center"
                  search={{ ...search, line: singleDueLine?.line_id }}
                  hash={singleDueLine ? undefined : 'buy-plan'}
                  className={actionStyle}
                >
                  {singleDueLine ? 'Review line' : 'Review buy plan'}
                </Link>
              </div>
            ) : (
              <p className="text-subtle">
                {plan?.lines.length
                  ? 'Purchase deadlines unavailable.'
                  : 'No purchases recommended for this plan.'}
              </p>
            )}
            <dl className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <dt className="font-medium">Budget</dt>
                <dd>
                  {Number.isFinite(data.spend) ? (
                    <>
                      <Amount value={data.spend} /> used
                    </>
                  ) : (
                    'Used amount unavailable'
                  )}
                </dd>
                <dd>
                  {data.unused !== undefined ? (
                    <>
                      <Amount value={data.unused} /> unused
                    </>
                  ) : (
                    'Unused amount unavailable'
                  )}
                </dd>
              </div>
              <div>
                <dt className="font-medium">Binding constraints</dt>
                <dd>
                  {binding.length
                    ? binding
                        .map(({ name }) => constraintNames[name])
                        .join(', ')
                    : 'None'}
                </dd>
              </div>
              <div>
                <dt className="font-medium">Largest destination share</dt>
                <dd>
                  {data.destination ? (
                    <Link
                      to="/app/command-center"
                      search={search}
                      hash="plan-allocation"
                      className={linkStyle}
                    >
                      {data.destination.label} ·{' '}
                      {formatPct(data.destination.spend / data.spend)}
                    </Link>
                  ) : (
                    'Unavailable'
                  )}
                </dd>
              </div>
              <div>
                <dt className="font-medium">Largest supplier share</dt>
                <dd>
                  {data.supplier ? (
                    <Link
                      to="/app/command-center"
                      search={{ ...search, line: data.supplier.line.line_id }}
                      className={linkStyle}
                    >
                      {data.supplier.line.supplier_name} ·{' '}
                      {formatPct(data.supplier.spend / data.spend)}
                    </Link>
                  ) : (
                    'Unavailable'
                  )}
                </dd>
              </div>
              <div>
                <dt className="font-medium">
                  <GlossaryLabel label={expectedUnsoldCostLabel} />
                </dt>
                <dd>
                  {Number.isFinite(data.unsold) ? (
                    <Amount value={data.unsold} />
                  ) : (
                    'Unavailable'
                  )}
                </dd>
              </div>
              <div>
                <dt className="font-medium">
                  <GlossaryLabel label={tailLossLabel} />
                </dt>
                <dd>
                  {data.cvar != null && Number.isFinite(data.cvar) ? (
                    <>
                      <Amount value={data.cvar} /> ·{' '}
                      <Link
                        to="/app/risk"
                        search={search}
                        className={inlineLinkStyle}
                      >
                        Open Risk Lab
                      </Link>
                    </>
                  ) : (
                    <>
                      Not computed for fast plans: run an exact plan or{' '}
                      <Link
                        to="/app/risk"
                        search={search}
                        className={inlineLinkStyle}
                      >
                        open Risk Lab
                      </Link>
                    </>
                  )}
                </dd>
              </div>
            </dl>
            {data.top.length > 0 && (
              <div className="border-t pt-3">
                <h3 className="font-semibold">Top lines by expected profit</h3>
                <ol className="mt-2 grid gap-1">
                  {data.top.map((line) => (
                    <li
                      key={line.line_id}
                      className="grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-2"
                    >
                      <div className="min-w-0">
                        <Link
                          to="/app/command-center"
                          search={{ ...search, line: line.line_id }}
                          className={linkStyle}
                        >
                          {line.product_name}
                        </Link>
                        <time
                          className="ml-2 text-xs text-subtle"
                          dateTime={line.travel_week}
                        >
                          {line.travel_week}
                        </time>
                      </div>
                      <span className="font-medium tabular-nums">
                        <Amount value={line.expected_profit} />
                      </span>
                      <Link
                        to="/app/pricing"
                        search={{
                          ...search,
                          product: line.product_id,
                          week: line.travel_week,
                        }}
                        aria-label={`Pricing & Timing for ${line.product_name}, ${line.travel_week}`}
                        title="Pricing & Timing"
                        className={buttonVariants({
                          variant: 'ghost',
                          size: 'icon-sm',
                        })}
                      >
                        <TrendingUp aria-hidden="true" />
                      </Link>
                    </li>
                  ))}
                </ol>
              </div>
            )}
            <div className="flex flex-wrap gap-2 border-t pt-3">
              <Link to="/app/pricing" search={search} className={actionStyle}>
                Pricing &amp; Timing
              </Link>
              <Link
                to="/app/command-center"
                search={search}
                hash="plan-diagnostics"
                className={actionStyle}
              >
                Plan diagnostics
              </Link>
            </div>
          </>
        ) : loading ? (
          <div role="status" aria-label="Loading decision summary">
            <Skeleton className="h-20" />
          </div>
        ) : (
          <p className="text-subtle">
            Choose a plan to see the next purchase decision.
          </p>
        )}
      </div>
    </section>
  );
}
