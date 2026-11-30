import { Amount } from '@/components/ui/amount';
import { GlossaryLabel } from '@/components/ui/glossary';
import type { SimSession } from '@/api/types';
import { MetricStrip } from '@/components/ui/metric-strip';
import { formatNumber, formatPct } from '@/lib/format';

export function LiveKpis({
  session,
  week,
}: {
  session: SimSession;
  week: string;
}) {
  const kpis = session.kpis;
  return (
    <MetricStrip
      label="Live operations summary"
      className="lg:grid-cols-4 lg:[&>section:nth-child(-n+4)]:border-b lg:[&>section:nth-child(4)]:border-r-0"
      metrics={[
        { label: 'Week', value: week, detail: 'Simulation' },
        {
          label: 'Sell-through to date',
          value: formatPct(kpis.sell_through_to_date),
          detail: 'Sold units / committed inventory',
        },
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
          label: 'Versus untouched plan',
          value: (
            <Amount
              value={kpis.realized_profit - kpis.static_plan_profit}
              signed
            />
          ),
          detail: 'Realized profit difference',
        },
        {
          label: 'Units sold',
          value: formatNumber(kpis.units_sold),
          detail: 'Cumulative settled bookings',
        },
        {
          label: 'Projected unsold',
          value: formatNumber(kpis.units_unsold_projected),
          detail: 'Units projected to remain at travel',
        },
      ].map((item) => ({
        ...item,
        term: <GlossaryLabel label={item.label} />,
        value: <span className="tabular-nums">{item.value}</span>,
      }))}
    />
  );
}
