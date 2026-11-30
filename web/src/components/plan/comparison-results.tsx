import { Amount } from '@/components/ui/amount';
import type { ReactNode } from 'react';
import { Card } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatNumber, formatPct } from '@/lib/format';
import type { PlanComparison } from './comparison';

type Value = PlanComparison['settings'][number]['a'];
type MetricFormat = PlanComparison['settings'][number]['format'];
const inrOptions = { compact: false, decimals: 2 } as const;

function formatValue(value: Value, kind?: MetricFormat) {
  if (typeof value === 'string') return value;
  if (kind === 'money') return <Amount value={value} options={inrOptions} />;
  if (value === null) return 'Unavailable';
  if (kind === 'percent') return formatPct(value, 2);
  return formatNumber(value, 2);
}

function formatDelta(value: number | null, kind: MetricFormat) {
  if (kind === 'money')
    return <Amount value={value} options={inrOptions} signed />;
  if (value === null) return 'Unavailable';
  if (kind === 'percent')
    return `${value > 0 ? '+' : ''}${formatNumber(value * 100, 2)} pp`;
  return formatNumber(value, 2);
}

function ComparisonTable({
  title,
  headers,
  children,
}: {
  title: string;
  headers: readonly string[];
  children: ReactNode;
}) {
  return (
    <Card appearance="section">
      <h2 className="mb-3 text-lg font-semibold tracking-tight">{title}</h2>
      <Table className="min-w-max text-left" aria-label={title}>
        <TableHeader>
          <TableRow>
            {headers.map((label) => (
              <TableHead key={label} scope="col">
                {label}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        {children}
      </Table>
    </Card>
  );
}

function NumericTable({
  title,
  rowHeading,
  rows,
}: {
  title: string;
  rowHeading: string;
  rows: PlanComparison['metrics'];
}) {
  return (
    <ComparisonTable
      title={title}
      headers={[rowHeading, 'Plan A', 'Plan B', 'Delta (B minus A)']}
    >
      <TableBody>
        {rows.map((row) => (
          <TableRow key={'key' in row ? String(row.key) : row.label}>
            <TableHead scope="row">{row.label}</TableHead>
            <TableCell>{formatValue(row.a, row.format)}</TableCell>
            <TableCell>{formatValue(row.b, row.format)}</TableCell>
            <TableCell>{formatDelta(row.delta, row.format)}</TableCell>
          </TableRow>
        ))}
        {!rows.length && (
          <TableRow>
            <TableCell colSpan={4}>
              No spend in either plan. Select a plan with buy lines to compare
              allocations.
            </TableCell>
          </TableRow>
        )}
      </TableBody>
    </ComparisonTable>
  );
}

export function ComparisonResults({
  comparison,
}: {
  comparison: PlanComparison;
}) {
  const { warnings, settings, metrics, destinations, kinds, lines } =
    comparison;
  return (
    <div className="space-y-5">
      {warnings.length > 0 && (
        <Card className="border-warning/30 p-4 text-sm text-warning">
          <ul
            className="list-disc space-y-1 pl-5"
            aria-label="Plan comparison warnings"
          >
            {warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </Card>
      )}
      <NumericTable
        title="Expected results"
        rowHeading="Metric"
        rows={metrics}
      />
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
        <ComparisonTable
          title="Request settings"
          headers={['Setting', 'Plan A', 'Plan B', 'Status']}
        >
          <TableBody>
            {settings.map((row) => (
              <TableRow
                key={row.label}
                className={row.a !== row.b ? 'bg-parchment' : undefined}
              >
                <TableHead scope="row">{row.label}</TableHead>
                <TableCell>{formatValue(row.a, row.format)}</TableCell>
                <TableCell>{formatValue(row.b, row.format)}</TableCell>
                <TableCell>{row.a !== row.b ? 'Different' : '—'}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </ComparisonTable>
        <ComparisonTable
          title="Buy line differences"
          headers={[
            'Buy line',
            'Change',
            'A quantity',
            'B quantity',
            'A spend',
            'B spend',
            'B minus A',
          ]}
        >
          <TableBody>
            {lines.changed.map(
              ({
                key,
                line,
                status,
                aQuantity,
                bQuantity,
                aSpend,
                bSpend,
                delta,
              }) => (
                <TableRow key={key}>
                  <TableHead scope="row">
                    {line.product_name}
                    <span className="block font-normal text-subtle">
                      {line.supplier_name} · {line.travel_week}
                    </span>
                  </TableHead>
                  <TableCell>{status}</TableCell>
                  <TableCell>{formatNumber(aQuantity)}</TableCell>
                  <TableCell>{formatNumber(bQuantity)}</TableCell>
                  <TableCell>
                    {<Amount value={aSpend} options={inrOptions} />}
                  </TableCell>
                  <TableCell>
                    {<Amount value={bSpend} options={inrOptions} />}
                  </TableCell>
                  <TableCell>{formatDelta(delta, 'money')}</TableCell>
                </TableRow>
              ),
            )}
            {lines.changed.length === 0 && (
              <TableRow>
                <TableCell colSpan={7}>
                  No buy lines changed. Review the request settings for other
                  differences.
                </TableCell>
              </TableRow>
            )}
            <TableRow>
              <TableHead scope="row" colSpan={4}>
                Unchanged lines subtotal ({formatNumber(lines.unchangedCount)})
              </TableHead>
              <TableCell>
                {<Amount value={lines.unchanged} options={inrOptions} />}
              </TableCell>
              <TableCell>
                {<Amount value={lines.unchanged} options={inrOptions} />}
              </TableCell>
              <TableCell>{formatDelta(0, 'money')}</TableCell>
            </TableRow>
          </TableBody>
          <TableFooter>
            <TableRow>
              <TableHead scope="row" colSpan={4}>
                Total line spend
              </TableHead>
              <TableCell>
                {<Amount value={lines.totalA} options={inrOptions} />}
              </TableCell>
              <TableCell>
                {<Amount value={lines.totalB} options={inrOptions} />}
              </TableCell>
              <TableCell>{formatDelta(lines.delta, 'money')}</TableCell>
            </TableRow>
            {(lines.differenceA !== 0 || lines.differenceB !== 0) && (
              <TableRow className="text-warning">
                <TableHead scope="row" colSpan={4}>
                  Plan spend less line spend
                </TableHead>
                <TableCell>{formatDelta(lines.differenceA, 'money')}</TableCell>
                <TableCell>{formatDelta(lines.differenceB, 'money')}</TableCell>
                <TableCell>—</TableCell>
              </TableRow>
            )}
          </TableFooter>
        </ComparisonTable>
      </div>
      <NumericTable
        title="Spend by destination"
        rowHeading="Destination"
        rows={destinations}
      />
      <NumericTable title="Spend by kind" rowHeading="Kind" rows={kinds} />
    </div>
  );
}
