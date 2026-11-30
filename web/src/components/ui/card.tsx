import type { ComponentProps } from 'react';
import { cn } from '@/lib/utils';
export function Card({
  className,
  appearance = 'card',
  ...props
}: ComponentProps<'div'> & { appearance?: 'card' | 'section' }) {
  return (
    <div
      className={cn(
        appearance === 'section'
          ? 'workspace-section max-w-full min-w-0 border-t pt-4'
          : 'max-w-full min-w-0 rounded-xl border bg-card text-card-foreground shadow-soft',
        className,
      )}
      {...props}
    />
  );
}
export function CardHeader({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div
      data-card-header
      className={cn('flex flex-col gap-2 p-6', className)}
      {...props}
    />
  );
}
export function CardTitle({
  className,
  children,
  ...props
}: ComponentProps<'h2'>) {
  return (
    <h2
      className={cn('text-lg font-semibold tracking-tight', className)}
      {...props}
    >
      {children}
    </h2>
  );
}
export function CardDescription({ className, ...props }: ComponentProps<'p'>) {
  return (
    <p
      className={cn('text-sm leading-relaxed text-subtle', className)}
      {...props}
    />
  );
}
export function CardContent({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div data-card-content className={cn('p-6 pt-0', className)} {...props} />
  );
}
export function CardFooter({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div className={cn('flex items-center p-6 pt-0', className)} {...props} />
  );
}
