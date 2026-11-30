import type { ComponentProps } from 'react';
import { cn } from '@/lib/utils';
export function Table({ className, ...props }: ComponentProps<'table'>) {
  return (
    <div
      className="relative w-full min-w-0 overflow-x-auto"
      role={props['aria-label'] ? 'region' : undefined}
      aria-label={
        props['aria-label'] ? props['aria-label'] + ' scroll area' : undefined
      }
      tabIndex={props['aria-label'] ? 0 : undefined}
    >
      <table
        className={cn('w-full caption-bottom text-sm tabular-nums', className)}
        {...props}
      />
    </div>
  );
}
export function TableHeader({ className, ...props }: ComponentProps<'thead'>) {
  return (
    <thead className={cn('bg-linen [&_tr]:border-b', className)} {...props} />
  );
}
export function TableBody({ className, ...props }: ComponentProps<'tbody'>) {
  return <tbody className={cn('border-b', className)} {...props} />;
}
export function TableFooter({ className, ...props }: ComponentProps<'tfoot'>) {
  return (
    <tfoot
      className={cn('border-t bg-secondary font-medium', className)}
      {...props}
    />
  );
}
export function TableRow({ className, ...props }: ComponentProps<'tr'>) {
  return (
    <tr
      className={cn(
        'border-b transition-colors hover:bg-secondary/60 data-[state=selected]:bg-secondary',
        className,
      )}
      {...props}
    />
  );
}
export function TableHead({ className, ...props }: ComponentProps<'th'>) {
  return (
    <th
      className={cn(
        'h-10 px-3 text-left align-middle font-medium text-subtle',
        className,
      )}
      {...props}
    />
  );
}
export function TableCell({ className, ...props }: ComponentProps<'td'>) {
  return (
    <td
      className={cn('px-3 py-2.5 align-middle tabular-nums', className)}
      {...props}
    />
  );
}
export function TableCaption({
  className,
  ...props
}: ComponentProps<'caption'>) {
  return (
    <caption className={cn('mt-4 text-sm text-subtle', className)} {...props} />
  );
}
