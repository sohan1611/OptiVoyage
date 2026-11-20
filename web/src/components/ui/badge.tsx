import type { ComponentProps } from 'react';
import { cva, type VariantProps } from 'class-variance-authority';
import { cn } from '@/lib/utils';
const badgeVariants = cva(
  'inline-flex w-fit items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium leading-none',
  {
    variants: {
      variant: {
        default:
          'border-transparent bg-coral-tint text-primary dark:text-coral',
        secondary: 'border-transparent bg-secondary text-secondary-foreground',
        success:
          'border-transparent bg-success-tint text-success dark:text-green',
        warning: 'border-transparent bg-warning-tint text-warning',
        destructive: 'border-transparent bg-rose-tint text-destructive',
        info: 'border-transparent bg-info-tint text-info',
        outline: 'border-border text-subtle',
      },
    },
    defaultVariants: { variant: 'default' },
  },
);
export function Badge({
  className,
  variant,
  ...props
}: ComponentProps<'span'> & VariantProps<typeof badgeVariants>) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}
