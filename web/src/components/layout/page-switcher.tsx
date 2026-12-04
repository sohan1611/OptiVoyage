import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { Search } from 'lucide-react';
import { useCanManageUsers } from '@/api/identity-hooks';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { planLabel, usePlanLibrary } from '@/lib/plan-library';
import { allNavItems } from './navigation';

export const openSwitcherEvent = 'optivoyage:open-switcher';

export function PageSwitcher({
  triggerClassName,
}: {
  triggerClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState('');
  const [cursor, setCursor] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLElement>(null);
  const listId = useId();
  const navigate = useNavigate();
  const plans = usePlanLibrary((state) => state.entries);
  const canManageUsers = useCanManageUsers();
  const matches = filter.trim().toLowerCase();
  const entries = [
    ...allNavItems
      .filter(({ slug }) => slug !== 'users' || canManageUsers)
      .map(({ slug, title, group }) => ({
        title,
        group,
        path: '/app/' + slug,
        plan: undefined as string | undefined,
        keywords: slug,
      })),
    ...plans.map((entry) => ({
      title: planLabel(entry.id, entry),
      group: 'Recent plans',
      path: '/app/command-center',
      plan: entry.id,
      keywords: entry.id,
    })),
  ].filter(({ title, group, keywords }) =>
    `${title} ${group} ${keywords}`.toLowerCase().includes(matches),
  );
  const selected = Math.min(cursor, Math.max(entries.length - 1, 0));
  const setVisibility = useCallback((show: boolean) => {
    setOpen(show);
    if (show) {
      if (
        document.activeElement instanceof HTMLElement &&
        !document.activeElement.closest('[role="dialog"]')
      ) {
        opener.current = document.activeElement;
      }
      setFilter('');
      setCursor(0);
    }
  }, []);
  useEffect(() => {
    const handle = (event: KeyboardEvent) => {
      if (
        (event.ctrlKey || event.metaKey) &&
        !event.altKey &&
        !event.shiftKey &&
        !event.isComposing &&
        event.key.toLowerCase() === 'k'
      ) {
        event.preventDefault();
        setVisibility(true);
      }
    };
    window.addEventListener('keydown', handle);
    return () => window.removeEventListener('keydown', handle);
  }, [setVisibility]);
  useEffect(() => {
    const show = (event: Event) => {
      setVisibility(true);
      if (event instanceof CustomEvent && event.detail instanceof HTMLElement) {
        opener.current = event.detail;
      }
    };
    window.addEventListener(openSwitcherEvent, show);
    return () => window.removeEventListener(openSwitcherEvent, show);
  }, [setVisibility]);
  useEffect(() => {
    if (open && entries.length)
      document
        .getElementById(`${listId}-${selected}`)
        ?.scrollIntoView({ block: 'nearest' });
  }, [open, entries.length, listId, selected]);

  const go = (index: number) => {
    const target = entries[index];
    if (!target) return;
    setOpen(false);
    void navigate({
      to: target.path,
      search: target.plan ? { plan: target.plan } : {},
    });
  };

  return (
    <Dialog open={open} onOpenChange={setVisibility}>
      <DialogTrigger asChild>
        <Button
          ref={trigger}
          size="icon"
          variant="ghost"
          className={triggerClassName}
          aria-label="Switch page"
          aria-keyshortcuts="Control+K Meta+K"
          title="Switch page (Ctrl+K)"
        >
          <Search aria-hidden="true" />
        </Button>
      </DialogTrigger>
      <DialogContent
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          input.current?.focus();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          (opener.current?.isConnected
            ? opener.current
            : trigger.current
          )?.focus();
          opener.current = null;
        }}
      >
        <DialogTitle className="pr-6">Switch page</DialogTitle>
        <DialogDescription>
          Search pages and recent plans. Use the arrow keys and Enter to open a
          result.
        </DialogDescription>
        <Input
          ref={input}
          role="combobox"
          aria-label="Search pages and recent plans"
          aria-expanded="true"
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={
            entries.length ? `${listId}-${selected}` : undefined
          }
          value={filter}
          onChange={(event) => {
            setFilter(event.target.value);
            setCursor(0);
          }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing || !entries.length) return;
            if (event.key === 'Enter') {
              event.preventDefault();
              go(selected);
            }
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              event.preventDefault();
              setCursor(
                (selected +
                  (event.key === 'ArrowDown' ? 1 : -1) +
                  entries.length) %
                  entries.length,
              );
            }
          }}
        />
        <div>
          <ul
            id={listId}
            role="listbox"
            aria-label="Matching pages and plans"
            className="max-h-[50dvh] divide-y overflow-auto rounded-md border"
          >
            {entries.map(({ title, group, path, plan }, index) => (
              <li key={plan ?? path} role="presentation">
                <button
                  type="button"
                  role="option"
                  tabIndex={-1}
                  id={`${listId}-${index}`}
                  aria-selected={selected === index}
                  className="grid w-full gap-0.5 px-3 py-2 text-left text-sm break-words aria-selected:bg-parchment"
                  onClick={() => go(index)}
                >
                  <span className="font-medium">{title}</span>
                  <span className="text-xs text-subtle">{group}</span>
                </button>
              </li>
            ))}
          </ul>
          {!entries.length && (
            <p role="status" className="text-sm text-subtle">
              No matches. Search by page name, plan label or plan ID.
            </p>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
