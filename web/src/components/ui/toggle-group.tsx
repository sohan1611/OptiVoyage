import type { ComponentProps } from 'react';
import { ToggleGroup as Primitive } from 'radix-ui';
import { cn } from '@/lib/utils';
export function ToggleGroup({
  className,
  ...props
}: ComponentProps<typeof Primitive.Root>) {
  return (
    <Primitive.Root
      className={cn(
        'inline-flex max-w-full flex-wrap items-center gap-1 rounded-lg border bg-card p-1',
        className,
      )}
      {...props}
    />
  );
}
export function ToggleGroupItem({
  className,
  ...props
}: ComponentProps<typeof Primitive.Item>) {
  return (
    <Primitive.Item
      className={cn(
        'inline-flex h-9 items-center justify-center gap-2 rounded-md px-3 text-sm font-medium text-subtle transition-colors hover:bg-secondary disabled:opacity-50 data-[state=on]:bg-accent data-[state=on]:text-accent-foreground',
        className,
      )}
      {...props}
    />
  );
}
