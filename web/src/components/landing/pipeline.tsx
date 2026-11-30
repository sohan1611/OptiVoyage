import { formatNumber } from '@/lib/format';

const steps = [
  {
    title: 'Market Twin',
    detail:
      'Bring hotel and flight offers together with simulated booking data.',
  },
  {
    title: 'Demand intelligence',
    detail:
      'Recover demand lost to sell-outs and forecast a range of plausible outcomes.',
  },
  {
    title: 'Risk-aware allocation',
    detail:
      'Optimize the portfolio within budget, then set a selling price and buy-by date.',
  },
  {
    title: 'Live re-planning',
    detail:
      'Re-forecast from simulated pickup and review whether to release or resell inventory.',
  },
] as const;

export function Pipeline() {
  return (
    <ol
      aria-label="Decision pipeline"
      className="mt-5 grid gap-y-4 sm:grid-cols-2 md:grid-cols-4 md:divide-x"
    >
      {steps.map(({ title, detail }, index) => (
        <li key={title} className="min-w-0 border-t pt-3 md:px-4 md:first:pl-0">
          <h3 className="flex gap-2 text-sm font-semibold">
            <span aria-hidden="true" className="text-accent-text">
              {formatNumber(index + 1)}
            </span>
            {title}
          </h3>
          <p className="mt-2 text-sm leading-relaxed text-subtle">{detail}</p>
        </li>
      ))}
    </ol>
  );
}
