import { Amount } from '@/components/ui/amount';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatINRWithExact, formatNumber } from '@/lib/format';
import '@/components/charts/optimizer-runtime';
import { useTheme } from '@/app/theme-context';
import type { PlanResponse, Frontier } from '@/api/types';
import { EChart } from '@/components/charts/EChart';
import {
  buildTreemapOption,
  buildSankeyOption,
  buildFrontierOption,
} from '@/components/charts/optimizer-options';
import { demandColors } from '@/components/charts/theme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

export function AllocationCharts({ plan }: { plan: PlanResponse }) {
  const { resolvedTheme } = useTheme();
  const colors = demandColors(resolvedTheme);
  return (
    <div className="grid min-w-0 gap-5 2xl:grid-cols-2">
      <div className="min-w-0 2xl:col-span-2">
        <Table aria-label="Allocation by destination">
          <TableHeader>
            <TableRow>
              {['Destination', 'Units', 'Spend', 'Expected profit'].map(
                (heading) => (
                  <TableHead key={heading} scope="col">
                    {heading}
                  </TableHead>
                ),
              )}
            </TableRow>
          </TableHeader>
          <TableBody>
            {plan.allocation.by_destination.map((row) => (
              <TableRow key={row.key}>
                <TableHead scope="row">{row.label}</TableHead>
                <TableCell>{formatNumber(row.units)}</TableCell>
                <TableCell>
                  <Amount value={row.spend} />
                </TableCell>
                <TableCell>
                  <Amount value={row.expected_profit} />
                </TableCell>
              </TableRow>
            ))}
            {!plan.allocation.by_destination.length && (
              <TableRow>
                <TableCell colSpan={4}>
                  No destination allocation was reported.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>
      <Card appearance="section" className="overflow-hidden">
        <CardHeader>
          <CardTitle>Allocation treemap</CardTitle>
          <p className="text-xs text-subtle">
            Size: spend · Colour: expected ROI, warm grey low to champagne high
          </p>
        </CardHeader>
        <CardContent>
          <EChart
            option={buildTreemapOption(plan, colors)}
            height={340}
            ariaLabel="Allocation by destination and product, sized by spend and coloured by expected ROI"
            summary={plan.allocation.by_destination
              .map(
                (destination) =>
                  destination.label +
                  ': ' +
                  formatINRWithExact(destination.spend) +
                  ' spend, ' +
                  formatINRWithExact(destination.expected_profit) +
                  ' expected profit.',
              )
              .join(' ')}
          />
        </CardContent>
      </Card>
      <Card appearance="section" className="overflow-hidden">
        <CardHeader>
          <CardTitle>Budget flow</CardTitle>
          <p className="text-xs text-subtle">
            Budget → inventory kind → destination
          </p>
        </CardHeader>
        <CardContent>
          <EChart
            option={buildSankeyOption(plan)}
            height={340}
            ariaLabel="Budget flow through hotels and flights to destinations, including unallocated funds"
            summary={
              'Budget ' +
              formatINRWithExact(plan.metrics.budget) +
              '; allocated ' +
              formatINRWithExact(plan.metrics.spend) +
              '; unallocated ' +
              formatINRWithExact(plan.metrics.budget - plan.metrics.spend) +
              '.'
            }
          />
        </CardContent>
      </Card>
    </div>
  );
}
export function FrontierChart({
  frontier,
  lambda,
}: {
  frontier: Frontier;
  lambda: number;
}) {
  const { resolvedTheme } = useTheme();
  return (
    <>
      <EChart
        option={buildFrontierOption(
          frontier,
          lambda,
          demandColors(resolvedTheme),
        )}
        height={340}
        ariaLabel="Efficient frontier: CVaR versus expected profit, with recommended knee and current risk appetite"
        summary={frontier.points
          .map(
            (point, index) =>
              (index === frontier.knee_index ? 'Recommended knee. ' : '') +
              'Risk appetite ' +
              formatNumber(point.risk_aversion, 2) +
              ': expected profit ' +
              formatINRWithExact(point.expected_profit) +
              ', CVaR ' +
              formatINRWithExact(point.cvar_95) +
              '.',
          )
          .join(' ')}
      />
      <p className="mt-3 text-xs text-subtle">
        The current λ marker is interpolated between computed points. The
        diamond marks the recommended knee.
      </p>
    </>
  );
}
