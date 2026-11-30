import { Amount } from '@/components/ui/amount';
import { useEffect, useRef, useState } from 'react';
import { alertSnoozePrefix, demoResetEvent } from '@/lib/storage';
import { z } from 'zod';
import type { SimActionResult, SimAlert } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { formatNumber } from '@/lib/format';
import { AlertActions, type ActionChoice } from './alert-actions';

const snoozeSchema = z.object({ week: z.string(), ids: z.array(z.string()) });
const snoozeKey = (id: string) => alertSnoozePrefix + id;

function readSnoozes(sessionId: string) {
  try {
    const saved: unknown = JSON.parse(
      sessionStorage.getItem(snoozeKey(sessionId)) ?? 'null',
    );
    const parsed = snoozeSchema.safeParse(saved);
    return parsed.success ? parsed.data : undefined;
  } catch {
    return undefined;
  }
}

type InboxProps = {
  sessionId: string;
  week: string;
  alerts: SimAlert[] | undefined;
  error: Error | null;
  retry: () => void;
  busy: boolean;
  preview: SimActionResult | undefined;
  onPreview: (alert: SimAlert, choice: ActionChoice) => void;
  onCancelPreview: () => void;
  respond: (alert: SimAlert, accept: boolean, choice?: ActionChoice) => void;
  onPickup: (alert: SimAlert) => void;
};

const controlStyle =
  'h-10 min-w-0 rounded-md border bg-card px-3 focus-visible:outline-2 focus-visible:outline-ring';

export function AlertInbox({
  sessionId,
  week,
  alerts,
  error,
  retry,
  busy,
  preview,
  onPreview,
  onCancelPreview,
  respond,
  onPickup,
}: InboxProps) {
  const [status, setStatus] = useState('open');
  const [order, setOrder] = useState('priority');
  const [severity, setSeverity] = useState('');
  const [snoozes, setSnoozes] = useState(() => readSnoozes(sessionId));
  useEffect(() => {
    const clear = () => setSnoozes(undefined);
    window.addEventListener(demoResetEvent, clear);
    return () => window.removeEventListener(demoResetEvent, clear);
  }, []);
  const statusControl = useRef<HTMLSelectElement>(null);
  const snoozed = new Set(snoozes?.week === week ? snoozes.ids : []);
  useEffect(() => {
    const saved = readSnoozes(sessionId);
    if (saved && saved.week !== week) {
      try {
        sessionStorage.removeItem(snoozeKey(sessionId));
      } catch {
        // The simulation remains usable without browser storage.
      }
    }
  }, [sessionId, week]);

  const snooze = (alert: SimAlert) => {
    const next = { week, ids: [...snoozed, alert.alert_id] };
    setSnoozes(next);
    try {
      sessionStorage.setItem(snoozeKey(sessionId), JSON.stringify(next));
    } catch {
      // Keep the snooze in memory for this visit if browser storage is blocked.
    }
    statusControl.current?.focus();
  };

  const sorted = [...(alerts ?? [])].sort((a, b) => {
    const byImpact = b.expected_impact - a.expected_impact;
    const byWeek = a.travel_week.localeCompare(b.travel_week);
    const byPriority = (b.priority ?? -Infinity) - (a.priority ?? -Infinity);
    const primary =
      order === 'priority'
        ? byPriority
        : order === 'impact'
          ? byImpact
          : byWeek;
    return (
      primary || byWeek || byImpact || a.alert_id.localeCompare(b.alert_id)
    );
  });
  const matches = (alert: SimAlert) =>
    (alert.status === 'open') === (status === 'open') &&
    (!severity || alert.severity === severity) &&
    (alert.status !== 'open' || !snoozed.has(alert.alert_id));
  const visibleCount = sorted.filter(matches).length;
  const snoozedCount = sorted.filter(
    (alert) => alert.status === 'open' && snoozed.has(alert.alert_id),
  ).length;

  return (
    <Card className="min-w-0 p-5">
      <h2 className="mb-4 font-display text-xl font-bold">
        Operational alerts
      </h2>
      <div className="mb-4 flex flex-wrap gap-3 text-sm">
        <label className="grid min-w-0 gap-1 font-medium">
          Alert status
          <select
            ref={statusControl}
            className={controlStyle}
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="open">Open</option>
            <option value="handled">Handled</option>
          </select>
        </label>
        <label className="grid min-w-0 gap-1 font-medium">
          Sort alerts
          <select
            className={controlStyle}
            value={order}
            onChange={(event) => setOrder(event.target.value)}
          >
            <option value="priority">Priority</option>
            <option value="impact">Expected impact</option>
            <option value="week">Travel week</option>
          </select>
        </label>
        <label className="grid min-w-0 gap-1 font-medium">
          Severity
          <select
            className={controlStyle}
            value={severity}
            onChange={(event) => setSeverity(event.target.value)}
          >
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="warning">Warning</option>
            <option value="info">Info</option>
          </select>
        </label>
      </div>
      {alerts ? (
        <>
          <p role="status" className="mb-3 text-xs text-subtle">
            {formatNumber(visibleCount)}{' '}
            {visibleCount === 1 ? 'alert' : 'alerts'} shown
            {snoozedCount > 0 &&
              ` · ${formatNumber(snoozedCount)} snoozed until next week`}
          </p>
          {sorted.length > 0 && (
            <ul className="grid gap-4" aria-label="Alerts">
              {/* Keep action inputs mounted while an alert is filtered out so its preview stays in sync. */}
              {sorted.map((alert) => (
                <li
                  key={alert.alert_id}
                  data-alert-id={alert.alert_id}
                  hidden={!matches(alert)}
                  className="rounded-lg border p-4"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant={
                        alert.severity === 'critical'
                          ? 'destructive'
                          : alert.severity === 'warning'
                            ? 'warning'
                            : 'info'
                      }
                    >
                      {alert.severity}
                    </Badge>
                    <Badge variant="outline">{alert.status}</Badge>
                    {alert.repeats > 0 && (
                      <TooltipProvider>
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <button
                              type="button"
                              className="rounded-md"
                              aria-label={`${formatNumber(alert.repeats)} earlier occurrences`}
                            >
                              <Badge variant="secondary">
                                ×{formatNumber(alert.repeats)}
                              </Badge>
                            </button>
                          </TooltipTrigger>
                          <TooltipContent>
                            Earlier open occurrences merged into this alert
                          </TooltipContent>
                        </Tooltip>
                      </TooltipProvider>
                    )}
                    <span className="text-xs text-subtle">{alert.week}</span>
                  </div>
                  <h3 className="mt-3 text-sm font-semibold">
                    {alert.product_name} · {alert.travel_week}
                  </h3>
                  <p className="mt-2 text-sm">{alert.message}</p>
                  <p className="mt-2 text-sm text-subtle">
                    Recommended: {alert.recommended_action.replaceAll('_', ' ')}{' '}
                    · Expected profit impact{' '}
                    {<Amount value={alert.expected_impact} signed />}
                  </p>
                  <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
                    <div>
                      <dt className="text-subtle">Exposure</dt>
                      <dd>
                        {alert.exposure == null ? (
                          'Unknown'
                        ) : (
                          <Amount value={alert.exposure} />
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-subtle">Weeks to travel</dt>
                      <dd>
                        {alert.weeks_to_travel == null
                          ? 'Unknown'
                          : formatNumber(alert.weeks_to_travel)}
                      </dd>
                    </div>
                  </dl>
                  {alert.status === 'open' && alert.week === week ? (
                    <AlertActions
                      alert={alert}
                      busy={busy}
                      preview={
                        preview?.alert_id === alert.alert_id
                          ? preview
                          : undefined
                      }
                      onPreview={onPreview}
                      onCancelPreview={onCancelPreview}
                      respond={respond}
                    />
                  ) : alert.status === 'open' ? (
                    <p className="mt-3 text-xs text-subtle">
                      Historical alert — actions are available only in the week
                      raised.
                    </p>
                  ) : null}
                  <Button
                    className="mt-2"
                    size="sm"
                    variant="ghost"
                    onClick={() => onPickup(alert)}
                  >
                    View pickup
                  </Button>

                  {alert.status === 'open' && (
                    <Button
                      className="mt-2"
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() => snooze(alert)}
                    >
                      Snooze until next week
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {visibleCount === 0 && (
            <EmptyState
              title={sorted.length ? 'No matching alerts' : 'No alerts yet'}
              description={
                sorted.length
                  ? 'Change the inbox filters to see other alerts.'
                  : 'Advance through the season to reveal pickup changes and inventory recommendations.'
              }
            />
          )}
        </>
      ) : (
        <QueryState label="alerts" error={error} retry={retry} />
      )}
    </Card>
  );
}
