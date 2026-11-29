import {
  ArrowDown,
  ArrowRight,
  ChartNoAxesCombined,
  Eye,
  Layers,
  Radio,
  RefreshCw,
  ScanLine,
  ShieldCheck,
  SlidersHorizontal,
  Tags,
  TrendingUp,
} from 'lucide-react';
import { Card } from '@/components/ui/card';

const steps = [
  { title: 'Signals', detail: 'Market + booking data', icon: Radio },
  { title: 'Unconstrain', detail: 'Recover lost demand', icon: ScanLine },
  { title: 'Forecast', detail: 'P05–P95', icon: ChartNoAxesCombined },
  { title: 'Scenarios', detail: 'Plausible futures', icon: Layers },
  {
    title: 'Optimize',
    detail: 'fast greedy · exact MILP + CVaR',
    icon: SlidersHorizontal,
  },
  { title: 'Price & time', detail: 'Sell price + buy-by date', icon: Tags },
  { title: 'Live ops', detail: 'Simulated pickup + actions', icon: RefreshCw },
] as const;

const ideas = [
  {
    title: 'Sees hidden demand',
    detail: 'Counts sales lost to sell-outs.',
    icon: Eye,
  },
  {
    title: 'Profit, not volume',
    detail: 'Newsvendor + portfolio optimizer within budget.',
    icon: TrendingUp,
  },
  {
    title: 'Risk-aware',
    detail:
      'The plan weighs average losses in the worst scenarios. Simulated actions include release and resale.',
    icon: ShieldCheck,
  },
] as const;

export function Pipeline() {
  return (
    <>
      <figure className="relative mt-10">
        <ol
          aria-label="Decision pipeline"
          className="relative grid gap-3 pl-7 lg:grid-cols-7 lg:gap-2 lg:pl-0"
        >
          {steps.map(({ title, detail, icon: Icon }, index) => (
            <li key={title} className="relative min-w-0">
              <Card className="flex h-full items-center gap-4 p-5 lg:flex-col lg:items-start lg:gap-0 lg:p-4">
                <Icon
                  className="size-6 shrink-0 text-info"
                  aria-hidden="true"
                />
                <div className="min-w-0">
                  <h3 className="font-semibold lg:mt-6">{title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-subtle">
                    {detail}
                  </p>
                </div>
              </Card>
              {index < steps.length - 1 && (
                <>
                  <ArrowDown
                    className="absolute -bottom-3.5 left-1/2 z-10 size-4 -translate-x-1/2 text-info lg:hidden"
                    aria-hidden="true"
                  />
                  <ArrowRight
                    className="absolute top-10 -right-3 z-10 hidden size-4 text-info lg:block"
                    aria-hidden="true"
                  />
                </>
              )}
            </li>
          ))}
        </ol>
        <svg
          viewBox="0 0 1000 60"
          preserveAspectRatio="none"
          className="ml-[35.7%] hidden h-12 w-[57.2%] text-info lg:block"
          fill="none"
          stroke="currentColor"
          aria-hidden="true"
          focusable="false"
        >
          <path
            d="M995 0V20Q995 40 970 40H30Q5 40 5 20V0M0 8L5 1L10 8"
            strokeWidth="1.5"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <svg
          viewBox="0 0 24 100"
          preserveAspectRatio="none"
          className="absolute top-[29%] bottom-9 left-0 h-[64%] w-5 text-info lg:hidden"
          fill="none"
          stroke="currentColor"
          aria-hidden="true"
          focusable="false"
        >
          <path
            d="M24 98H12Q3 98 3 94V6Q3 2 12 2H24M18 0L24 2L18 4"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <figcaption className="mt-5 flex items-center justify-center gap-2 pl-7 text-center font-mono text-xs leading-relaxed text-info lg:mt-0 lg:ml-[35.7%] lg:w-[57.2%] lg:pl-0">
          <RefreshCw className="size-4 shrink-0" aria-hidden="true" />
          re-forecast from simulated pickup
        </figcaption>
      </figure>
      <div className="mt-10 grid gap-4 md:grid-cols-3">
        {ideas.map(({ title, detail, icon: Icon }) => (
          <Card key={title} className="p-6">
            <Icon className="size-6 text-info" aria-hidden="true" />
            <h3 className="mt-5 text-lg font-semibold">{title}</h3>
            <p className="mt-2 leading-relaxed text-subtle">{detail}</p>
          </Card>
        ))}
      </div>
    </>
  );
}
