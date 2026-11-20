import { useEffect } from 'react';

export function PageMetadata({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  useEffect(() => {
    const previousTitle = document.title;
    const existing = document.head.querySelector<HTMLMetaElement>(
      'meta[name="description"]',
    );
    const meta = existing ?? document.createElement('meta');
    const previousDescription = meta.getAttribute('content');
    meta.name = 'description';
    meta.content = description;
    if (!existing) document.head.append(meta);
    document.title = title + ' \u00b7 OptiVoyage';
    return () => {
      document.title = previousTitle;
      if (!existing) meta.remove();
      else if (previousDescription === null) meta.removeAttribute('content');
      else meta.content = previousDescription;
    };
  }, [title, description]);
  return null;
}
