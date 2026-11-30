import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { SimSession } from '@/api/types';
import { Card } from '@/components/ui/card';
import { formatNumber, formatPct } from '@/lib/format';

export function LiveKpis({ session }: { session: SimSession }) {
  const kpis = session.kpis;
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {[
        {
          label: 'Realized profit',
          value: <Amount value={kpis.realized_profit} />,
          detail: (
            <>
              Untouched plan <Amount value={kpis.static_plan_profit} /> · Delta{' '}
              <Amount value={kpis.realized_profit - kpis.static_plan_profit} />
            </>
          ),
        },
        {
          label: 'Units sold',
          value: formatNumber(kpis.units_sold),
          detail: 'Cumulative settled bookings',
        },
        {
          label: 'Sell-through to date',
          value: formatPct(kpis.sell_through_to_date),
          detail: 'Sold units / committed inventory',
        },
        {
          label: 'Projected unsold',
          value: formatNumber(kpis.units_unsold_projected),
          detail: 'Units projected to remain at travel',
        },
      ].map((item) => (
        <Card
          role="region"
          aria-label={item.label}
          key={item.label}
          className="p-5"
        >
          <h2 className="text-sm text-subtle">
            <GlossaryLabel label={item.label} />
          </h2>
          <p className="mt-3 font-mono text-2xl font-semibold">{item.value}</p>
          <p className="mt-2 text-xs text-subtle">{item.detail}</p>
        </Card>
      ))}
    </div>
  );
}
