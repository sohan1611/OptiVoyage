/** Build-time API root shared by JSON requests and server-sent job events. */
export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)
    ?.trim()
    .replace(/\/+$/, '') || '/api/v1';

/** Rebase the API contract's root-relative job links onto the configured API root. */
export function apiEventUrl(path: string): string {
  const url = new URL(path, 'http://localhost');
  const suffix = url.pathname.replace(/^\/api\/v1(?=\/|$)/, '');
  return `${API_BASE_URL}${suffix}${url.search}`;
}
