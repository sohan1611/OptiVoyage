import type { MetaResponse, PlanResponse } from '@/api/types';
import { Button } from '@/components/ui/button';
import { downloadSnapshot } from '@/lib/download';
import { temporaryStorage } from '@/lib/provenance';
import { downloadManifest } from './manifest';

export function PlanDownloads({
  plan,
  meta,
}: {
  plan: PlanResponse;
  meta?: MetaResponse;
}) {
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
      </div>
    </div>
  );
}
