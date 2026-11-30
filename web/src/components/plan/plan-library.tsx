import { Amount } from '@/components/ui/amount';
import { Link } from '@tanstack/react-router';
import { ApiError } from '@/api/client';
import { usePlan } from '@/api/hooks';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { labelPlan, type PlanLibraryEntry } from '@/lib/plan-library';
import { solverLabel } from '@/lib/solver';

const linkStyle = 'text-info underline underline-offset-4';

function LibraryRow({
  entry,
  remove,
  compareWith,
}: {
  entry: PlanLibraryEntry;
  remove: (id: string) => void;
  compareWith?: string;
}) {
  const { id, label } = entry;
  const plan = usePlan(id, true);
  const missing = plan.error instanceof ApiError && plan.error.status === 404;
  const saved = !plan.error && plan.data;
  const name = label || id;

  return (
    <li className="grid min-w-0 gap-2 border-b py-3 last:border-b-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h3 className="min-w-0 font-medium break-all">{name}</h3>
        {label && <span className="min-w-0 break-all text-subtle">{id}</span>}
        {saved && (
          <span className="text-subtle">
            {<Amount value={saved.request.budget} />} · {saved.request.mode} ·{' '}
            {solverLabel(saved.solver)}
          </span>
        )}
        {missing ? (
          <span role="status" className="text-warning">
            This plan is no longer on the demo server.
          </span>
        ) : plan.error ? (
          <>
            <span role="status" className="text-warning">
              Unable to check this plan.
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void plan.refetch()}
            >
              Retry
            </Button>
          </>
        ) : !plan.data ? (
          <span role="status" className="text-subtle">
            Checking plan…
          </span>
        ) : null}
      </div>
      {saved && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            const value = new FormData(event.currentTarget).get('label');
            if (typeof value === 'string') labelPlan(id, value);
          }}
        >
          <label className="grid min-w-0 gap-1">
            <span className="sr-only">Label for {id}</span>
            <Input
              name="label"
              defaultValue={label}
              placeholder="Optional label"
              maxLength={80}
            />
          </label>
          <Button variant="outline" size="sm" type="submit">
            Save label
          </Button>
        </form>
      )}
      <div className="flex flex-wrap items-center gap-3">
        {saved && (
          <>
            <Link
              to="/app/command-center"
              search={{ plan: id }}
              className={linkStyle}
            >
              Open plan
            </Link>
            <Link
              to="/app/compare"
              search={(search) => ({
                ...search,
                a: id,
                b: compareWith === id ? undefined : compareWith,
              })}
              className={linkStyle}
            >
              Compare
            </Link>
          </>
        )}
        <Button
          variant="ghost"
          size="sm"
          aria-label={`Remove ${name} from plan library`}
          onClick={() => remove(id)}
        >
          Remove
        </Button>
      </div>
    </li>
  );
}

export function PlanLibrary({
  entries,
  remove,
  compareWith,
}: {
  entries: PlanLibraryEntry[];
  remove: (id: string) => void;
  compareWith?: string;
}) {
  return (
    <Card
      role="region"
      aria-labelledby="plan-library-title"
      className="p-5 text-sm"
    >
      <h2
        id="plan-library-title"
        className="text-lg font-semibold tracking-tight"
      >
        Plan library
      </h2>
      <p className="mt-2 text-subtle">
        Plans created or opened in this browser appear here, most recent first.
      </p>
      {entries.length ? (
        <ul className="mt-2" aria-label="Saved plans">
          {entries.map((entry) => (
            <LibraryRow
              key={entry.id}
              entry={entry}
              remove={remove}
              compareWith={compareWith}
            />
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-subtle">
          No saved plans yet.{' '}
          <Link to="/app/command-center" className={linkStyle}>
            Open Command Center
          </Link>{' '}
          to create one.
        </p>
      )}
    </Card>
  );
}
