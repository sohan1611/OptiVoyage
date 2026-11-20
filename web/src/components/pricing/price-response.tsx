import { EmptyState } from '@/components/ui/empty-state';
import type { PricingCurve } from '@/api/types';
import { useTheme } from '@/app/theme-context';
import { EChart } from '@/components/charts/EChart';
import { buildPriceResponseOption } from '@/components/charts/analysis-options';
import { demandColors } from '@/components/charts/theme';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatINR, formatNumber } from '@/lib/format';

export function PriceResponse({ curve }: { curve: PricingCurve }) {
  const { resolvedTheme } = useTheme();
  return (
    <div className="min-w-0 space-y-5">
      <Card className="min-w-0 overflow-hidden">
        <CardHeader className="gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle>Price response</CardTitle>
            <Badge variant="info">
              Elasticity {formatNumber(curve.elasticity, 2)}
            </Badge>
          </div>
          <dl className="grid grid-cols-2 gap-3 text-sm lg:grid-cols-4">
            {(
              [
                ['Current price', curve.current_price],
                ['Optimal price', curve.optimal_price],
                ['Market rate', curve.market_rate],
                ['Unit cost', curve.unit_cost],
              ] as const
            ).map(([label, value]) => (
              <div key={label}>
                <dt className="text-xs text-subtle">{label}</dt>
                <dd className="mt-1 font-mono">{formatINR(value)}</dd>
              </div>
            ))}
          </dl>
        </CardHeader>
        <CardContent>
          {curve.points.length ? (
            <EChart
              option={buildPriceResponseOption(
                curve,
                demandColors(resolvedTheme),
              )}
              height={380}
              ariaLabel="Expected profit and expected demand versus selling price with current and optimal price markers"
              summary={
                'Current price ' +
                formatINR(curve.current_price) +
                ', optimal price ' +
                formatINR(curve.optimal_price) +
                ', market rate ' +
                formatINR(curve.market_rate) +
                ', unit cost ' +
                formatINR(curve.unit_cost) +
                '.'
              }
            />
          ) : (
            <EmptyState
              title="No data available"
              description="No price-response points available for this product and travel week."
            />
          )}
        </CardContent>
      </Card>
      <Card className="min-w-0 overflow-hidden">
        <CardHeader>
          <CardTitle>Markdown ladder</CardTitle>
        </CardHeader>
        <CardContent>
          {curve.markdown_ladder.length ? (
            <Table aria-label="Markdown ladder">
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">Days before travel</TableHead>
                  <TableHead scope="col">Price</TableHead>
                  <TableHead scope="col">Trigger</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {curve.markdown_ladder.map((step, index) => (
                  <TableRow key={`${step.days_before}-${index}`}>
                    <TableCell>{formatNumber(step.days_before)}</TableCell>
                    <TableCell>{formatINR(step.price)}</TableCell>
                    <TableCell>{step.trigger}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState
              title="No data available"
              description="No markdown steps recommended."
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
