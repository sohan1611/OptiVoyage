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
  withOverlay = true,
  ...props
}: ComponentProps<typeof Primitive.Content> & {
  side?: 'left' | 'right';
  closeLabel?: string;
  withOverlay?: boolean;
}) {
  return (
    <Primitive.Portal>
      {withOverlay && <DialogOverlay />}
      <Primitive.Content
        className={cn(
          'fixed inset-y-0 z-50 flex w-[min(20rem,calc(100vw-2rem))] flex-col overflow-y-auto overscroll-contain border bg-card text-card-foreground shadow-float',
          side === 'left' ? 'left-0 border-r' : 'right-0 border-l',
          className,
        )}
        {...props}
      >
        {children}
        <Primitive.Close
          aria-label={closeLabel}
          className="absolute top-4 right-3 grid size-8 place-items-center rounded-md text-subtle hover:bg-linen hover:text-foreground"
        >
          <X className="size-5" />
        </Primitive.Close>
      </Primitive.Content>
    </Primitive.Portal>
  );
}
export function SheetHeader({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div
      className={cn(
        'mb-4 border-b bg-linen px-4 py-5 pr-12 sm:px-6 sm:pr-12',
        className,
      )}
      {...props}
    />
  );
}
export function SheetFooter({ className, ...props }: ComponentProps<'div'>) {
  return <div className={cn('mt-auto border-t p-5', className)} {...props} />;
}
