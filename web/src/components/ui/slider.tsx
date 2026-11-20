import type { ComponentProps } from 'react';
import { Slider as Primitive } from 'radix-ui';
import { cn } from '@/lib/utils';
export function Slider({
  className,
  defaultValue,
  value,
  ...props
}: ComponentProps<typeof Primitive.Root>) {
  const values = value ?? defaultValue ?? [0];
  return (
    <Primitive.Root
      defaultValue={defaultValue}
      value={value}
      className={cn(
        'relative flex touch-none items-center select-none data-[disabled]:opacity-50 data-[orientation=horizontal]:h-5 data-[orientation=horizontal]:w-full data-[orientation=vertical]:h-44 data-[orientation=vertical]:w-5 data-[orientation=vertical]:flex-col',
        className,
      )}
      {...props}
    >
      <Primitive.Track className="relative grow overflow-hidden rounded-full bg-secondary data-[orientation=horizontal]:h-1.5 data-[orientation=vertical]:w-1.5">
        <Primitive.Range className="absolute rounded-full bg-primary data-[orientation=horizontal]:h-full data-[orientation=vertical]:w-full" />
      </Primitive.Track>
      {values.map((_, index) => (
        <Primitive.Thumb
          key={index}
          aria-valuetext={props['aria-valuetext']}
          aria-label={
            props['aria-label']
              ? values.length > 1
                ? props['aria-label'] + ' ' + (index + 1).toString()
                : props['aria-label']
              : 'Value ' + (index + 1).toString()
          }
          className="block size-5 rounded-full border-2 border-primary bg-card shadow-soft focus-visible:ring-2 focus-visible:ring-ring"
        />
      ))}
    </Primitive.Root>
  );
}
