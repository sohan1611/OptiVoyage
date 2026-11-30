import { useEffect, useState } from 'react';
import { useMeta } from '@/api/hooks';
import { PageHeader } from '@/components/layout/page-header';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import {
  builtInPreferences,
  planningPreferences,
  riskProfiles,
  savePlanningPreferences,
  type PlanningPreferences,
} from '@/lib/planning-preferences';
import { validateBudget } from '@/components/command-center/budget';
import { HelpDialog } from '@/components/settings/help-dialog';
import { demoResetEvent } from '@/lib/storage';
import { SystemStatus } from '@/components/settings/system-status';

function makeDraft(prefs: PlanningPreferences) {
  return {
    budget: prefs.budget?.toString() ?? '',
    risk_profile: prefs.risk_profile,
    max_destination_share: String(
      Math.round(prefs.max_destination_share * 10000) / 100,
    ),
    max_supplier_share: String(
      Math.round(prefs.max_supplier_share * 10000) / 100,
    ),
    number_display: prefs.number_display,
  };
}

export default function Settings() {
  const meta = useMeta();
  const [draft, setDraft] = useState(() => makeDraft(planningPreferences()));
  const [status, setStatus] = useState('');
  useEffect(() => {
    const clear = () => {
      setDraft(makeDraft(builtInPreferences));
      setStatus('');
    };
    window.addEventListener(demoResetEvent, clear);
    return () => window.removeEventListener(demoResetEvent, clear);
  }, []);
  const budget = draft.budget.trim() ? validateBudget(draft.budget) : null;
  const cap = (value: string) => Number(value) / 100;
  const capError = (value: string) =>
    Number.isFinite(cap(value)) && cap(value) >= 0.05 && cap(value) <= 1
      ? ''
      : 'Enter a percentage from 5 to 100.';
  const destinationError = capError(draft.max_destination_share);
  const supplierError = capError(draft.max_supplier_share);
  const invalid = Boolean(budget?.error || destinationError || supplierError);
  const edit = <K extends keyof typeof draft>(
    field: K,
    value: (typeof draft)[K],
  ) => {
    setDraft((current) => ({ ...current, [field]: value }));
    setStatus('');
  };
  return (
    <>
      <PageHeader
        eyebrow="Workspace / Make it yours"
        title="Settings"
        actions={<HelpDialog />}
        description="Planning defaults apply when you create a plan. Preferences are stored in this browser."
      />
      <div className="grid min-w-0 gap-y-10 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section
          aria-labelledby="planning-preferences"
          className="min-w-0 lg:pr-10"
        >
          <h2
            id="planning-preferences"
            className="text-lg font-semibold tracking-tight"
          >
            Planning preferences
          </h2>
          <p className="mt-1 text-sm text-subtle">
            Changes apply to new plans, not existing saved plans.
          </p>
          <form
            className="space-y-5"
            onSubmit={(event) => {
              event.preventDefault();
              if (invalid) return;
              const saved = savePlanningPreferences({
                ...draft,
                budget: budget?.value ?? null,
                max_destination_share: cap(draft.max_destination_share),
                max_supplier_share: cap(draft.max_supplier_share),
              });
              setStatus(
                saved
                  ? 'Preferences saved.'
                  : 'Preferences applied for this visit. Browser storage is unavailable.',
              );
            }}
          >
            <div className="mt-4 border-t">
              <label className="grid gap-2 border-b py-4 text-sm font-medium sm:grid-cols-[minmax(0,1fr)_minmax(0,20rem)] sm:items-center sm:gap-x-6">
                Default budget (INR)
                <Input
                  value={draft.budget}
                  placeholder={String(meta.data?.default_budget ?? '')}
                  aria-invalid={Boolean(budget?.error)}
                  aria-describedby="settings-budget-help"
                  onChange={(event) => edit('budget', event.target.value)}
                />
                <span
                  id="settings-budget-help"
                  className={
                    'font-normal sm:col-start-2 ' +
                    (budget?.error ? 'text-destructive' : 'text-subtle')
                  }
                >
                  {budget?.error ?? 'Leave blank to use the demo default.'}
                </span>
              </label>
              <label className="grid gap-2 border-b py-4 text-sm font-medium sm:grid-cols-[minmax(0,1fr)_minmax(0,20rem)] sm:items-center sm:gap-x-6">
                Risk profile
                <select
                  className="h-9 w-full rounded-md border bg-card px-3 font-normal"
                  value={draft.risk_profile}
                  onChange={(event) =>
                    edit(
                      'risk_profile',
                      event.target.value as PlanningPreferences['risk_profile'],
                    )
                  }
                >
                  {Object.keys(riskProfiles).map((profile) => (
                    <option key={profile}>{profile}</option>
                  ))}
                </select>
              </label>
              {(
                [
                  [
                    'max_destination_share',
                    'Maximum share per destination (%)',
                    destinationError,
                  ],
                  [
                    'max_supplier_share',
                    'Maximum share per supplier (%)',
                    supplierError,
                  ],
                ] as const
              ).map(([field, label, error]) => (
                <label
                  key={field}
                  className="grid gap-2 border-b py-4 text-sm font-medium sm:grid-cols-[minmax(0,1fr)_minmax(0,20rem)] sm:items-center sm:gap-x-6"
                >
                  {label}
                  <Input
                    type="number"
                    min={5}
                    max={100}
                    step="any"
                    value={draft[field]}
                    aria-invalid={Boolean(error)}
                    aria-describedby={error ? field + '-error' : undefined}
                    onChange={(event) => edit(field, event.target.value)}
                  />
                  {error && (
                    <span
                      id={field + '-error'}
                      className="font-normal text-destructive sm:col-start-2"
                    >
                      {error}
                    </span>
                  )}
                </label>
              ))}
              <label className="grid gap-2 border-b py-4 text-sm font-medium sm:grid-cols-[minmax(0,1fr)_minmax(0,20rem)] sm:items-center sm:gap-x-6">
                Number display
                <select
                  className="h-9 w-full rounded-md border bg-card px-3 font-normal"
                  value={draft.number_display}
                  onChange={(event) =>
                    edit(
                      'number_display',
                      event.target
                        .value as PlanningPreferences['number_display'],
                    )
                  }
                >
                  <option value="compact">Lakh / crore</option>
                  <option value="raw">Raw INR</option>
                </select>
              </label>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" disabled={invalid}>
                Save preferences
              </Button>
              <Dialog>
                <DialogTrigger asChild>
                  <Button type="button" variant="outline">
                    Reset preferences
                  </Button>
                </DialogTrigger>
                <DialogContent>
                  <DialogTitle>Reset planning preferences?</DialogTitle>
                  <DialogDescription>
                    Restore the built-in defaults for this browser.
                  </DialogDescription>
                  <DialogFooter>
                    <DialogClose asChild>
                      <Button type="button" variant="outline">
                        Cancel
                      </Button>
                    </DialogClose>
                    <DialogClose asChild>
                      <Button
                        type="button"
                        onClick={() => {
                          savePlanningPreferences(builtInPreferences);
                          setDraft(makeDraft(builtInPreferences));
                          setStatus('Preferences reset.');
                        }}
                      >
                        Reset to defaults
                      </Button>
                    </DialogClose>
                  </DialogFooter>
                </DialogContent>
              </Dialog>
              <p role="status" className="text-sm text-subtle">
                {status}
              </p>
            </div>
          </form>
        </section>
        <SystemStatus meta={meta.data} metaError={meta.isError} />
      </div>
    </>
  );
}
