import {
  useEffect,
  useId,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from 'react';
import { X } from 'lucide-react';
import { Button } from './button';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from './sheet';

const desktop = '(min-width: 64rem)';
const isDesktop = () => window.matchMedia(desktop).matches;
function subscribe(onChange: () => void) {
  const media = window.matchMedia(desktop);
  media.addEventListener('change', onChange);
  return () => media.removeEventListener('change', onChange);
}

export function ResponsiveDetail({
  open,
  label,
  title,
  description,
  closeLabel,
  empty,
  onClose,
  restoreFocus,
  mobileWidth = 'w-[min(30rem,calc(100vw-2rem))]',
  children,
}: {
  open: boolean;
  label: string;
  title: string;
  description?: string;
  closeLabel: string;
  empty: string;
  onClose: () => void;
  restoreFocus: () => void;
  mobileWidth?: string;
  children: ReactNode;
}) {
  const docked = useSyncExternalStore(subscribe, isDesktop, () => false);
  const heading = useRef<HTMLHeadingElement>(null);
  const panel = useRef<HTMLElement>(null);
  const headingId = useId();
  const close = () => {
    onClose();
    restoreFocus();
  };

  useEffect(() => {
    if (open && docked) heading.current?.focus({ preventScroll: true });
  }, [open, docked]);
  useEffect(() => {
    const element = panel.current;
    if (!element || !open) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.defaultPrevented) {
        onClose();
        restoreFocus();
      }
    };
    element.addEventListener('keydown', escape);
    return () => element.removeEventListener('keydown', escape);
  }, [open, docked, onClose, restoreFocus]);

  if (docked) {
    return (
      <section
        ref={panel}
        aria-labelledby={headingId}
        className="min-w-0 rounded-md border bg-linen p-5"
      >
        {open ? (
          <>
            <header className="relative mb-4 border-b pr-9 pb-4">
              <p className="eyebrow mb-2">{label}</p>
              <h2
                ref={heading}
                tabIndex={-1}
                id={headingId}
                className="text-xl font-semibold wrap-anywhere"
              >
                {title}
              </h2>
              {description && (
                <p className="mt-1 text-sm wrap-anywhere text-subtle">
                  {description}
                </p>
              )}
              <Button
                className="absolute top-0 right-0"
                size="icon-sm"
                variant="ghost"
                aria-label={closeLabel}
                onClick={close}
              >
                <X aria-hidden="true" />
              </Button>
            </header>
            {children}
          </>
        ) : (
          <>
            <h2 id={headingId} className="text-lg font-semibold">
              {label}
            </h2>
            <p className="mt-2 text-sm text-subtle">{empty}</p>
          </>
        )}
      </section>
    );
  }
  return (
    <Sheet
      open={open}
      onOpenChange={(visible) => {
        if (!visible) onClose();
      }}
    >
      <SheetContent
        className={mobileWidth}
        closeLabel={closeLabel}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          restoreFocus();
        }}
      >
        <SheetHeader>
          <SheetTitle>{title}</SheetTitle>
          <SheetDescription className="wrap-anywhere">
            {description ?? label}
          </SheetDescription>
        </SheetHeader>
        <div className="min-w-0 px-4 pb-5 sm:px-6">{children}</div>
      </SheetContent>
    </Sheet>
  );
}
