import { Amount } from '@/components/ui/amount';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { formatPct, formatUnits } from '@/lib/format';

export function Recommendation() {
  return (
    <div className="relative isolate mx-auto w-full max-w-xl py-12 sm:py-20">
      <svg
        viewBox="0 0 520 540"
        className="absolute inset-0 -z-10 h-full w-full text-info"
        aria-hidden="true"
        focusable="false"
      >
        <g fill="none" stroke="currentColor" strokeWidth="1" opacity="0.2">
          <circle cx="274" cy="282" r="170" strokeDasharray="3 7" />
          <circle cx="274" cy="282" r="235" strokeDasharray="2 9" />
          <path d="M274 282Q80 180 110 73M274 282Q365 180 420 90M274 282Q50 300 48 395M274 282Q420 260 460 405M274 282Q290 400 280 505" />
        </g>
        <g className="fill-info" opacity="0.65">
          <circle cx="110" cy="73" r="4" />
          <circle cx="420" cy="90" r="4" />
          <circle cx="48" cy="395" r="4" />
          <circle cx="460" cy="405" r="4" />
          <circle cx="280" cy="505" r="4" />
        </g>
        <g className="fill-info font-mono text-xs">
          <text x="123" y="77">
            DEL
          </text>
          <text x="433" y="94">
            CCU
          </text>
          <text x="60" y="399">
            BOM
          </text>
          <text x="421" y="430">
            BLR
          </text>
          <text x="293" y="509">
            GOI
          </text>
        </g>
      </svg>
      <Card className="mx-auto w-[92%] overflow-hidden border-line-2 shadow-float sm:w-[86%]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b bg-secondary/70 px-5 py-4 sm:px-7">
          <span className="eyebrow text-[0.6875rem]">Buy recommendation</span>
          <Badge variant="info">Illustrative</Badge>
        </div>
        <div className="p-5 sm:p-7">
          <p className="font-mono text-xs text-info">HOTELS / GOI</p>
          <h2 className="mt-3 font-display text-3xl font-bold tracking-tight">
            Goa · 4★ beach hotels
          </h2>
          <p className="mt-2 text-sm text-subtle">20–31 Dec</p>
          <div className="mt-6 rounded-lg border border-primary/20 bg-coral-tint p-4">
            <p className="text-lg font-semibold">
              Buy {formatUnits(120, 'room-nights')}
            </p>
            <p className="mt-1 text-sm text-secondary-foreground">by 27 Nov</p>
          </div>
          <dl className="mt-6 grid grid-cols-2 gap-x-4 gap-y-6">
            <div>
              <dt className="text-sm text-subtle">Buy at</dt>
              <dd className="mt-1 font-mono text-lg font-medium">
                {<Amount value={5200} />}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-subtle">Sell at</dt>
              <dd className="mt-1 font-mono text-lg font-medium">
                {<Amount value={6800} />}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-subtle">Expected profit</dt>
              <dd className="mt-1 font-mono text-xl font-medium text-info">
                {<Amount value={135000} />}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-subtle">Loss risk</dt>
              <dd className="mt-1 font-mono text-xl font-medium">
                {formatPct(0.06, 0)}
              </dd>
            </div>
          </dl>
        </div>
        <p className="border-t px-5 py-4 text-xs leading-relaxed text-subtle sm:px-7">
          Illustrative decision · Sample inputs, not a live offer or measured
          result.
        </p>
      </Card>
    </div>
  );
}
