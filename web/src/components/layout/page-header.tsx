import { PageMetadata } from './page-metadata';
import type { ReactNode } from 'react';
export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow: string;
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-col justify-between gap-5 xl:flex-row xl:items-end">
      <PageMetadata title={title} description={description} />
      <div className="max-w-3xl min-w-0">
        <p className="eyebrow mb-3">{eyebrow}</p>
        <h1 className="display text-[clamp(2.25rem,4vw,3.5rem)] break-words">
          {title}
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-subtle">
          {description}
        </p>
      </div>
      {actions && (
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {actions}
        </div>
      )}
    </div>
  );
}
