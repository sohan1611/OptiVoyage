import { useRef } from 'react';
import { useBlocker } from '@tanstack/react-router';
import { usePlanningStore } from '@/api/planning-store';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';

export function BudgetDraftDialog() {
  const opener = useRef<HTMLElement>(null);
  const blocker = useBlocker({
    withResolver: true,
    enableBeforeUnload: false,
    shouldBlockFn: ({ next }) => {
      const draft = usePlanningStore.getState().draft;
      const nextPlan = 'plan' in next.search ? next.search.plan : undefined;
      return Boolean(
        draft && next.pathname.startsWith('/app/') && nextPlan !== draft.planId,
      );
    },
  });
  if (blocker.status !== 'blocked') return null;
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) blocker.reset();
      }}
    >
      <DialogContent
        onOpenAutoFocus={() => {
          if (document.activeElement instanceof HTMLElement)
            opener.current = document.activeElement;
        }}
        onCloseAutoFocus={(event) => {
          if (opener.current?.isConnected) {
            event.preventDefault();
            opener.current.focus();
          }
        }}
      >
        <DialogTitle>Discard the unsaved budget?</DialogTitle>
        <DialogDescription>
          The budget draft belongs to the current plan.
        </DialogDescription>
        <DialogFooter>
          <Button variant="outline" onClick={blocker.reset}>
            Keep editing
          </Button>
          <Button
            onClick={() => {
              usePlanningStore.getState().setDraft(null);
              blocker.proceed();
            }}
          >
            Discard and switch plan
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
