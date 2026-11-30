import { Info } from 'lucide-react';
import { Popover } from 'radix-ui';
import { glossary } from '@/lib/glossary';

export function GlossaryDefinition({ label }: { label: string }) {
  const definition = glossary.find(([, pattern]) => pattern.test(label))?.[2];
  if (!definition) return null;
  return (
    <Popover.Root>
      <Popover.Trigger
        type="button"
        aria-label={`Definition of ${label}`}
        className="ml-1 inline-flex rounded-sm p-0.5 align-middle text-subtle hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
      >
        <Info className="size-3" aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          aria-label={`Definition of ${label}`}
          sideOffset={6}
          collisionPadding={12}
          className="z-50 w-64 max-w-[calc(100vw-1.5rem)] rounded-md border bg-card p-3 text-sm font-normal text-card-foreground shadow-float"
        >
          {definition}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

export function GlossaryLabel({ label }: { label: string }) {
  return (
    <>
      <span>{label}</span>
      <GlossaryDefinition label={label} />
    </>
  );
}
