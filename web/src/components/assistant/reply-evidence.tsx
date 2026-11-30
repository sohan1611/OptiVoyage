import { defaultParseSearch, Link } from '@tanstack/react-router';
import type { AssistantResponse } from '@/api/types';
import { allNavItems } from '@/components/layout/navigation';
import { Badge } from '@/components/ui/badge';

const routes = allNavItems.map(({ slug }) => `/app/${slug}` as const);

function resolvePath(path: string) {
  if (!path.startsWith('/app/') || path.includes('\\')) return undefined;
  try {
    const origin = 'https://workspace.invalid';
    const url = new URL(path, origin);
    const to = routes.find((route) => route === url.pathname);
    if (url.origin === origin && to)
      return {
        to,
        search: defaultParseSearch(url.search),
        hash: url.hash.slice(1),
      };
  } catch {
    // A malformed reference is skipped.
  }
  return undefined;
}

type Evidence = Pick<AssistantResponse, 'tools_used' | 'references'>;

export function ReplyEvidence({ tools_used, references }: Evidence) {
  const links = references.flatMap((reference) => {
    const route = resolvePath(reference.path);
    return route ? [{ ...reference, route }] : [];
  });
  return (
    <>
      {tools_used.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Lookups used">
          {tools_used.map(({ name, summary }, index) => (
            <li key={`${name}-${index}`} className="min-w-0">
              <Badge
                variant="secondary"
                className="max-w-full break-words whitespace-normal"
              >
                {summary}
              </Badge>
            </li>
          ))}
        </ul>
      )}
      {links.length > 0 && (
        <ul
          className="mt-2 flex flex-wrap gap-x-3 gap-y-1"
          aria-label="References"
        >
          {links.map(({ id, label, route, kind }, index) => (
            <li key={`${kind}-${id}-${index}`}>
              <Link
                {...route}
                className="text-info underline underline-offset-4"
              >
                {label}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
