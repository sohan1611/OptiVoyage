import { Amount } from '@/components/ui/amount';
import { Link } from '@tanstack/react-router';
import { format, isValid, parseISO } from 'date-fns';
import type { PlanLine, PlanResponse } from '@/api/types';
import { buttonVariants } from '@/components/ui/button-variants';
import { Skeleton } from '@/components/ui/skeleton';
import { formatNumber, formatPct } from '@/lib/format';

import { constraintNames } from '@/components/plan/constraint-format';

const linkStyle = 'text-info underline underline-offset-4';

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
              <h3 className="font-editorial text-2xl leading-tight">
                <Link
                  to="/app/command-center"
                  search={{ ...search, line: singleDueLine?.line_id }}
                  hash={singleDueLine ? undefined : 'buy-plan'}
                  className={linkStyle}
                >
                  {formatNumber(data.due.length)}{' '}
                  {data.due.length === 1 ? 'line' : 'lines'} must be bought by{' '}
                  {format(parseISO(data.deadline), 'dd MMM yyyy')}
                </Link>
                {data.dueSpend !== undefined && (
                  <>
                    {' '}
                    — <Amount value={data.dueSpend} />
                  </>
                )}
              </h3>
            ) : (
              <p className="text-subtle">
                {plan?.lines.length
                  ? 'Purchase deadlines unavailable.'
                  : 'No purchases recommended for this plan.'}
              </p>
            )}
            {binding.length > 0 && (
              <p>
                <Link
                  to="/app/command-center"
                  search={search}
                  hash="plan-diagnostics"
                  className={linkStyle}
                >
                  Binding constraints
                </Link>
                {' · '}
                {binding.map(({ name }) => constraintNames[name]).join(', ')}
              </p>
            )}
            <dl className="grid grid-cols-2 gap-3">
              <div>
                <dt className="font-medium">
                  {plan?.lines.length ? (
                    <Link
                      to="/app/command-center"
                      search={search}
                      hash="buy-plan"
                      className={linkStyle}
                    >
                      Budget
                    </Link>
                  ) : (
                    'Budget'
                  )}
                </dt>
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
                <dt className="font-medium">
                  <Link to="/app/risk" search={search} className={linkStyle}>
                    Capital at risk
                  </Link>
                </dt>
                <dd>
                  {data.cvar != null && Number.isFinite(data.cvar) ? (
                    <>
                      <Amount value={data.cvar} /> (CVaR₉₅)
                    </>
                  ) : Number.isFinite(data.unsold) ? (
                    <>
                      <Amount value={data.unsold} /> (expected unsold cost)
                    </>
                  ) : (
                    'Unavailable'
                  )}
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
            </dl>
            {data.top.length > 0 && (
              <div className="border-t pt-3">
                <h3 className="font-semibold">Top lines by expected profit</h3>
                <ol className="mt-2 grid gap-1">
                  {data.top.map((line) => (
                    <li
                      key={line.line_id}
                      className="flex flex-wrap items-baseline gap-x-3 gap-y-1"
                    >
                      <Link
                        to="/app/command-center"
                        search={{ ...search, line: line.line_id }}
                        className={linkStyle}
                      >
                        {line.product_name} · {line.travel_week}
                      </Link>
                      <span className="font-medium tabular-nums">
                        {<Amount value={line.expected_profit} />}
                      </span>
                      <Link
                        to="/app/pricing"
                        search={{
                          ...search,
                          product: line.product_id,
                          week: line.travel_week,
                        }}
                        aria-label={`Pricing & Timing for ${line.product_name}, ${line.travel_week}`}
                        className={linkStyle}
                      >
                        Pricing &amp; Timing
                      </Link>
                    </li>
                  ))}
                </ol>
              </div>
            )}
            <div className="flex flex-wrap gap-2 border-t pt-3">
              <Link
                to="/app/pricing"
                search={search}
                className={buttonVariants({ variant: 'outline', size: 'sm' })}
              >
                Pricing &amp; Timing
              </Link>
              <Link
                to="/app/command-center"
                search={search}
                hash="plan-diagnostics"
                className={buttonVariants({ variant: 'outline', size: 'sm' })}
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
