export const webBuildSha = __WEB_BUILD_SHA__ || null;

/** True when both builds report a commit and they differ (prefix match tolerates short SHAs). */
export function buildsDiffer(
  web: string | null,
  api: string | null | undefined,
) {
  if (!web || !api) return false;
  return !(web.startsWith(api) || api.startsWith(web));
}
