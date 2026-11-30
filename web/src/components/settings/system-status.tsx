import { useServerHealth } from '@/api/health';
import type { MetaResponse } from '@/api/types';
import { Card } from '@/components/ui/card';
import { buildsDiffer, webBuildSha } from '@/lib/build-info';

const short = (sha: string | null | undefined) =>
  sha ? sha.slice(0, 12) : 'local build';

/** Shows which web and API builds are running and whether restricted features apply. */
export function SystemStatus({
  meta,
  metaError,
}: {
  meta: MetaResponse | undefined;
  metaError: boolean;
}) {
  const health = useServerHealth();
  const build = meta?.build;
  const reachable = health.isSuccess
    ? 'Reachable'
    : health.isError
      ? 'Unreachable'
      : 'Checking…';
  const restricted = meta
    ? Object.values(meta.capabilities).filter((item) => !item.available).length
    : 0;
  const rows: [string, string][] = [
    ['Web build', short(webBuildSha)],
    [
      'API build',
      build ? short(build.git_sha) : metaError ? 'Unavailable' : '…',
    ],
    ['API version', build?.api_version ?? '…'],
    ['Engine version', build?.engine_version ?? meta?.engine_version ?? '…'],
    ['Built at', build?.built_at ?? 'not recorded'],
    ['Server profile', build?.profile ?? '…'],
    [
      'Restricted computations',
      build
        ? build.compute_mode === 'baked'
          ? `Served from precomputed results (${restricted} restricted features)`
          : 'Computed live'
        : '…',
    ],
    ['API status', reachable],
  ];
  return (
    <Card className="mt-6 p-5" role="region" aria-label="System status">
      <h2 className="font-display text-xl font-bold">System status</h2>
      {buildsDiffer(webBuildSha, build?.git_sha) && (
        <p role="alert" className="mt-3 text-sm text-warning">
          The web app and the API come from different builds. Reload after the
          deployment finishes; if this persists, results may not match.
        </p>
      )}
      <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-subtle">{label}</dt>
            <dd className="font-mono break-all">{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
