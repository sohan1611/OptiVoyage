import { useServerHealth } from '@/api/health';
import type { MetaResponse } from '@/api/types';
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
    <section
      aria-label="System status"
      className="min-w-0 border-t pt-6 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-8"
    >
      <h2 className="text-lg font-semibold tracking-tight">System status</h2>
      {buildsDiffer(webBuildSha, build?.git_sha) && (
        <p role="alert" className="mt-3 text-sm text-warning">
          The web app and the API come from different builds. Reload after the
          deployment finishes; if this persists, results may not match.
        </p>
      )}
      <dl className="mt-4 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="border-b py-3">
            <dt className="text-subtle">{label}</dt>
            <dd className="mt-1 text-right font-medium break-all tabular-nums">
              {value}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
