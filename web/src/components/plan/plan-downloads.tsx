import type { MetaResponse, PlanReportFormat, PlanResponse } from '@/api/types';
import { usePlanReport } from '@/api/procurement-hooks';
import { useSelectedPlanRecovery } from '@/api/planning-store';
import { Button } from '@/components/ui/button';
import {
  attachmentFilename,
  downloadBlob,
  downloadSnapshot,
} from '@/lib/download';
import { ErrorCard } from '@/components/ui/error-card';
import { temporaryStorage } from '@/lib/provenance';
import { downloadManifest } from './manifest';

const reports = [
  { format: 'pdf', label: 'Executive summary (PDF)' },
  { format: 'xlsx', label: 'Detailed workbook (XLSX)' },
] as const;

export function PlanDownloads({
  plan,
  meta,
}: {
  plan: PlanResponse;
  meta?: MetaResponse;
}) {
  const report = usePlanReport();
  const format = report.variables?.format;
  const isCurrent = report.variables?.id === plan.plan_id;
  const error = isCurrent ? report.error : null;
  const missing = useSelectedPlanRecovery(report.variables?.id, report.error);
  const startReport = (requested: PlanReportFormat) =>
    report.mutate(
      { id: plan.plan_id, format: requested },
      {
        onSuccess: ({ blob, disposition }) => {
          const id =
            plan.plan_id
              .replace(/[^A-Za-z0-9._-]/g, '_')
              .slice(0, 96)
              .replace(/^[._-]+|[._-]+$/g, '') || 'plan';
          const fallback = `optivoyage-plan-${id}.${requested}`;
          downloadBlob(attachmentFilename(disposition, fallback), blob);
        },
      },
    );
  return (
    <div className="space-y-2">
      <p className="text-sm text-subtle">{temporaryStorage}</p>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          onClick={() =>
            downloadSnapshot(`optivoyage-${plan.plan_id}.json`, { plan }, meta)
          }
        >
          Download JSON
        </Button>
        <Button variant="outline" onClick={() => downloadManifest(plan, meta)}>
          Download draft purchase manifest (CSV)
        </Button>
        {reports.map(({ format: kind, label }) => (
          <Button
            key={kind}
            variant="outline"
            disabled={report.isPending || (isCurrent && missing)}
            onClick={() => startReport(kind)}
          >
            {label}
          </Button>
        ))}
      </div>
      {report.isPending && (
        <p role="status" className="text-sm text-subtle">
          Preparing{' '}
          {format === 'pdf' ? 'executive summary' : 'detailed workbook'}…
        </p>
      )}
      {error && !missing && format && (
        <ErrorCard
          error={error}
          title="Unable to download report"
          retry={() => startReport(format)}
          retryLabel="Retry report download"
        />
      )}
    </div>
  );
}
