import type { ComponentProps } from 'react';
import { Dialog as Primitive } from 'radix-ui';
import { X } from 'lucide-react';
import { DialogOverlay } from './dialog';
import { cn } from '@/lib/utils';
export const Sheet = Primitive.Root;
export const SheetTrigger = Primitive.Trigger;
export const SheetClose = Primitive.Close;
export const SheetTitle = Primitive.Title;
export const SheetDescription = Primitive.Description;
export function SheetContent({
  className,
  children,
  side = 'right',
  closeLabel = 'Close navigation',
  ...props
}: ComponentProps<typeof Primitive.Content> & {
  side?: 'left' | 'right';
  closeLabel?: string;
}) {
  return (
    <Primitive.Portal>
      <DialogOverlay />
      <Primitive.Content
        className={cn(
          'fixed inset-y-0 z-50 flex w-[min(20rem,calc(100vw-2rem))] flex-col overflow-y-auto border bg-card text-card-foreground shadow-float',
          side === 'left' ? 'left-0 border-r' : 'right-0 border-l',
          className,
        )}
        {...props}
      >
        {children}
        <Primitive.Close
          aria-label={closeLabel}
          className="absolute top-5 right-4 rounded-md p-1 text-subtle hover:text-foreground"
        >
          <X className="size-5" />
        </Primitive.Close>
      </Primitive.Content>
    </Primitive.Portal>
  );
}
export function SheetHeader({ className, ...props }: ComponentProps<'div'>) {
  return <div className={cn('p-6 pr-12', className)} {...props} />;
}
export function SheetFooter({ className, ...props }: ComponentProps<'div'>) {
  return <div className={cn('mt-auto p-6', className)} {...props} />;
}
