import { Amount } from '@/components/ui/amount';
import { EmptyState } from '@/components/ui/empty-state';
import type { PricingCurve } from '@/api/types';
import type { ReactNode } from 'react';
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
import { formatINRWithExact, formatNumber } from '@/lib/format';

export function PriceResponse({
  curve,
  timing,
}: {
  curve: PricingCurve;
  timing: ReactNode;
}) {
  const { resolvedTheme } = useTheme();
  const withinGuardrails =
    curve.optimal_price >= curve.price_floor &&
    curve.optimal_price <= curve.price_cap;
  return (
    <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <div className="min-w-0 space-y-6">
        <Card appearance="section" className="overflow-hidden">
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
                  <dd className="mt-1 font-mono">{<Amount value={value} />}</dd>
                </div>
              ))}
            </dl>
          </CardHeader>
          <CardContent className="space-y-4">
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
                  formatINRWithExact(curve.current_price) +
                  ', optimal price ' +
                  formatINRWithExact(curve.optimal_price) +
                  ', market rate ' +
                  formatINRWithExact(curve.market_rate) +
                  ', unit cost ' +
                  formatINRWithExact(curve.unit_cost) +
                  '.'
                }
              />
            ) : (
              <EmptyState
                title="No data available"
                description="No price-response points available for this product and travel week. Choose a different product or week."
              />
            )}
          </CardContent>
        </Card>
        <Card appearance="section" className="overflow-hidden">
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
                      <TableCell>{<Amount value={step.price} />}</TableCell>
                      <TableCell>{step.trigger}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <EmptyState
                title="No data available"
                description="No markdown steps recommended. Review the price response before changing the current price."
              />
            )}
          </CardContent>
        </Card>
      </div>
      <div className="min-w-0 space-y-6 lg:border-l lg:pl-6">
        {timing}
        <section className="border-t pt-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold">Pricing guardrails</h2>
            <Badge variant={withinGuardrails ? 'outline' : 'warning'}>
              {withinGuardrails
                ? 'Recommended price within guardrails'
                : 'Recommended price outside guardrails'}
            </Badge>
          </div>
          <dl className="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <dt className="text-subtle">Floor</dt>
              <dd>
                <Amount value={curve.price_floor} />
              </dd>
            </div>
            <div>
              <dt className="text-subtle">Cap</dt>
              <dd>
                <Amount value={curve.price_cap} />
              </dd>
            </div>
            <div>
              <dt className="text-subtle">Break-even price</dt>
              <dd>
                <Amount value={curve.break_even_price} />
              </dd>
              {curve.break_even_reason && (
                <dd className="text-subtle">{curve.break_even_reason}</dd>
              )}
            </div>
            <div>
              <dt className="text-subtle">Fitted price support</dt>
              <dd>
                {curve.support_band ? (
                  <>
                    <Amount value={curve.support_band.min} /> –{' '}
                    <Amount value={curve.support_band.max} />
                  </>
                ) : (
                  '—'
                )}
              </dd>
              <dd className="text-subtle">
                {curve.support_reason ??
                  (curve.support_band
                    ? 'Prices the model was fitted on. Triangles mark extrapolated prices.'
                    : 'No observed price support was reported.')}
              </dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  );
}
