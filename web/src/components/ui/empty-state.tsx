import type { ReactNode } from 'react';
import { Layers3, type LucideIcon } from 'lucide-react';
import { Card } from './card';
import { Badge } from './badge';

export function EmptyState({
  title = 'The next layer of intelligence.',
  description,
  panels = [],
  children,
  icon: Icon = Layers3,
}: {
  title?: string;
  description: string;
  panels?: readonly string[];
  children?: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <Card role="status" className="relative min-w-0 overflow-hidden p-6 sm:p-8">
      {panels.length > 0 && (
        <div className="mb-8 flex items-start justify-between gap-3">
          <span className="flex size-12 items-center justify-center rounded-xl border bg-paper">
            <Icon className="size-5 text-subtle" aria-hidden="true" />
          </span>
          <Badge variant="outline">Coming next</Badge>
        </div>
      )}
      <h2 className="font-display text-xl font-bold tracking-tight">{title}</h2>
      <p className="mt-3 max-w-xl text-sm leading-relaxed text-subtle">
        {description}
      </p>
      {children}
      {panels.length > 0 && (
        <div className="mt-7 border-t pt-5">
          <p className="eyebrow mb-4">Planned panels</p>
          <ul className="grid gap-3 sm:grid-cols-2">
            {panels.map((panel) => (
              <li
                key={panel}
                className="flex items-start gap-3 text-sm leading-relaxed text-subtle"
              >
                <span
                  className="mt-2 size-1.5 shrink-0 rounded-full bg-line-2"
                  aria-hidden="true"
                />
                {panel}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
