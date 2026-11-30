import type { ImportValidation } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatNumber } from '@/lib/format';
import { humanize } from '@/lib/import-plan';

const COVERAGE_ROWS = 20;

/** Dry-run outcome: blocking errors first, then what would be stored and its coverage. */
export function ValidationResults({ result }: { result: ImportValidation }) {
  const issues = [...result.issues].sort((a, b) =>
    a.severity === b.severity ? 0 : a.severity === 'error' ? -1 : 1,
  );
  const covered = new Set(result.coverage.map((row) => row.product_id));
  const stayWeeks = result.coverage
    .filter((row) => row.table === 'bookings')
    .map((row) => row.completed_stay_weeks);
  return (
    <section aria-label="Dry run results" className="space-y-5">
      <div role="status" className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant={result.valid ? 'success' : 'destructive'}>
          {result.valid ? 'Ready to publish' : 'Fix errors before publishing'}
        </Badge>
        <span>
          {formatNumber(result.errors)} errors · {formatNumber(result.warnings)}{' '}
          warnings · {formatNumber(result.history_weeks)} history weeks
        </span>
      </div>
      {issues.length > 0 && (
        <Table aria-label="Import issues">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Severity</TableHead>
              <TableHead scope="col">Table</TableHead>
              <TableHead scope="col">Problem</TableHead>
              <TableHead scope="col">Example rows</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {issues.map((issue, index) => (
              <TableRow key={`${issue.table}-${issue.code}-${index}`}>
                <TableCell>
                  <Badge
                    variant={
                      issue.severity === 'error' ? 'destructive' : 'warning'
                    }
                  >
                    {issue.severity === 'error' ? 'Error' : 'Warning'}
                  </Badge>
                </TableCell>
                <TableCell>{humanize(issue.table)}</TableCell>
                <TableCell className="min-w-64 whitespace-normal">
                  {issue.message}
                </TableCell>
                <TableCell>
                  {issue.rows.length
                    ? issue.rows.map((row) => formatNumber(row)).join(', ')
                    : '—'}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <p className="text-xs text-subtle">
        Row numbers count data rows from 1 across a table&apos;s files in upload
        order, excluding the header row. File contents are never echoed back.
      </p>
      <div className="grid gap-5 lg:grid-cols-2">
        <Table aria-label="Rows to store">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Table</TableHead>
              <TableHead scope="col" className="text-right">
                Rows
              </TableHead>
              <TableHead scope="col">Source</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {result.tables.map((table) => (
              <TableRow key={table.table}>
                <TableCell>{humanize(table.table)}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {formatNumber(table.rows)}
                </TableCell>
                <TableCell>
                  {table.supplied
                    ? 'Your files'
                    : 'Not supplied (stored empty)'}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Table aria-label="File fingerprints">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">File</TableHead>
              <TableHead scope="col" className="text-right">
                Rows
              </TableHead>
              <TableHead scope="col">SHA-256</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {result.sources.map((source) => (
              <TableRow key={`${source.table}-${source.file}`}>
                <TableCell className="max-w-48 truncate" title={source.file}>
                  {source.file}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {formatNumber(source.rows)}
                </TableCell>
                <TableCell className="font-mono text-xs" title={source.sha256}>
                  {source.sha256.slice(0, 12)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {result.coverage.length > 0 && (
        <div className="space-y-2">
          <p className="text-sm">
            {formatNumber(covered.size)} products have observations
            {stayWeeks.length > 0 &&
              ` · completed stay weeks with bookings: ${formatNumber(Math.min(...stayWeeks))}–${formatNumber(Math.max(...stayWeeks))}`}
            .
          </p>
          <Table aria-label="Coverage by product">
            <TableHeader>
              <TableRow>
                <TableHead scope="col">Table</TableHead>
                <TableHead scope="col">Product</TableHead>
                <TableHead scope="col">Observed</TableHead>
                <TableHead scope="col">Stay weeks</TableHead>
                <TableHead scope="col" className="text-right">
                  Completed stays
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {result.coverage.slice(0, COVERAGE_ROWS).map((row) => (
                <TableRow key={`${row.table}-${row.product_id}`}>
                  <TableCell>{humanize(row.table)}</TableCell>
                  <TableCell>{row.product_id}</TableCell>
                  <TableCell>
                    {row.event_start
                      ? `${row.event_start} – ${row.event_end}`
                      : '—'}
                  </TableCell>
                  <TableCell>
                    {row.stay_start
                      ? `${row.stay_start} – ${row.stay_end}`
                      : '—'}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatNumber(row.completed_stay_weeks)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {result.coverage.length > COVERAGE_ROWS && (
            <p className="text-xs text-subtle">
              Showing {COVERAGE_ROWS} of {formatNumber(result.coverage.length)}{' '}
              coverage rows.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
