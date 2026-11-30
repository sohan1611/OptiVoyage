import type { PlanLine } from '@/api/types';

export type Dot = 'hotel' | 'flight' | 'risk';

const DOTS = 24;
const flat = [0.35, 0.45, 0.4, 0.55, 0.5, 0.6];

const normalize = (values: readonly number[]) => {
  const max = Math.max(...values, 0);
  return max > 0 ? values.map((value) => value / max) : values.map(() => 0);
};

/** Small, data-driven series for the KPI cards, all scaled to 0..1. */
export function kpiSeries(lines: readonly PlanLine[]) {
  if (!lines.length)
    return {
      spend: flat,
      pace: flat.map((_, index) => index / (flat.length - 1)),
      profit: flat,
      sellThrough: flat,
      dots: Array<Dot>(DOTS).fill('risk'),
    };
  const weeks = [...new Set(lines.map((line) => line.travel_week))].sort();
  const byWeek = (pick: (line: PlanLine) => number) =>
    weeks.map((week) =>
      lines
        .filter((line) => line.travel_week === week)
        .reduce((sum, line) => sum + pick(line), 0),
    );
  const weeklySpend = byWeek((line) => line.spend);
  let running = 0;
  const cumulative = weeklySpend.map((value) => (running += value));
  const total = running || 1;
  const spend = cumulative.map((value) => value / total);
  const pace = weeks.map((_, index) =>
    weeks.length > 1 ? index / (weeks.length - 1) : 1,
  );
  const months = [...new Set(lines.map((line) => line.travel_week.slice(0, 7)))]
    .sort()
    .slice(0, 6);
  const profit = normalize(
    months.map((month) =>
      lines
        .filter((line) => line.travel_week.startsWith(month))
        .reduce((sum, line) => sum + Math.max(0, line.expected_profit), 0),
    ),
  );
  const sold = byWeek((line) => line.expected_sales);
  const bought = byWeek((line) => line.quantity);
  const sellThrough = sold.map((value, index) =>
    bought[index] ? value / bought[index] : 0,
  );
  const share = (count: number) => Math.round((count / lines.length) * DOTS);
  const risky = share(
    lines.filter((line) => line.sell_through_probability < 0.5).length,
  );
  const flights = share(
    lines.filter(
      (line) =>
        line.kind === 'flight_block' && line.sell_through_probability >= 0.5,
    ).length,
  );
  const hotels = Math.max(0, DOTS - risky - flights);
  const dots: Dot[] = [
    ...Array<Dot>(hotels).fill('hotel'),
    ...Array<Dot>(flights).fill('flight'),
    ...Array<Dot>(risky).fill('risk'),
  ].slice(0, DOTS);
  // Interleave so the grid reads as a mix rather than solid bands.
  const mixed = dots.map((_, index) => dots[(index * 7) % DOTS]!);
  return {
    spend,
    pace,
    profit: profit.length ? profit : flat,
    sellThrough: sellThrough.length > 1 ? sellThrough : flat,
    dots: mixed,
  };
}
