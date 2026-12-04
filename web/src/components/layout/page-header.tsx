import { PageMetadata } from './page-metadata';
import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';
export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  metadata,
  className,
}: {
  eyebrow: string;
  title: string;
  description: string;
  actions?: ReactNode;
  metadata?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'mb-6 flex flex-col justify-between gap-3 border-b pb-4 sm:flex-row sm:items-center',
        className,
      )}
    >
      <PageMetadata title={title} description={description} />
      <div className="max-w-3xl min-w-0">
        <p className="eyebrow mb-2">{eyebrow}</p>
        <h1 className="display text-[clamp(2.25rem,4vw,3rem)] break-words">
          {title}
        </h1>
        <p className="mt-2 max-w-2xl text-base leading-relaxed text-subtle">
          {description}
        </p>
        {metadata}
      </div>
      {actions && (
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {actions}
        </div>
      )}
    </div>
  );
}
