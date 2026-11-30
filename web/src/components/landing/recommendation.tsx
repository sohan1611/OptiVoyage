import { Amount } from '@/components/ui/amount';
import { formatPct } from '@/lib/format';

export function Recommendation() {
  return (
    <section
      aria-labelledby="example-heading"
      className="rounded-md border bg-parchment p-5 sm:p-7"
    >
      <p className="eyebrow">Example recommendation / simulated market</p>
      <h2
        id="example-heading"
        className="mt-3 font-editorial text-4xl leading-tight"
      >
        A balanced buy plan
      </h2>
      <dl className="mt-5 grid grid-cols-3 divide-x border-y py-4 text-sm">
        <div className="min-w-0 pr-2 sm:pr-4">
          <dt className="text-xs text-subtle sm:text-sm">Budget used</dt>
          <dd className="mt-1 text-xl font-medium break-words sm:text-3xl">
            <Amount value={42_000_000} options={{ decimals: 1 }} />
          </dd>
          <dd className="mt-1 text-xs text-subtle">INR</dd>
        </div>
        <div className="min-w-0 px-2 sm:px-4">
          <dt className="text-xs text-subtle sm:text-sm">Expected profit</dt>
          <dd className="mt-1 text-xl font-medium break-words sm:text-3xl">
            <Amount value={8_200_000} options={{ decimals: 0 }} />
          </dd>
          <dd className="mt-1 text-xs text-subtle">INR</dd>
        </div>
        <div className="min-w-0 pl-2 sm:pl-4">
          <dt className="text-xs text-subtle sm:text-sm">Sell-through</dt>
          <dd className="mt-1 text-xl font-medium sm:text-3xl">
            {formatPct(0.88, 0)}
          </dd>
          <dd className="mt-1 text-xs text-subtle">Estimated</dd>
        </div>
      </dl>
      <h3 className="mt-4 font-semibold">Recommended inventory</h3>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-subtle">
        <li>Dubai hotels</li>
        <li>Bangkok flights</li>
        <li>Singapore hotels</li>
      </ul>
      <p className="mt-4 text-xs text-subtle">
        Illustrative decision using sample inputs. No live offers or measured
        results.
      </p>
    </section>
  );
}
