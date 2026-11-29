import { downloadSnapshot } from '@/lib/download';
import { useMeta } from '@/api/hooks';
import { useCallback, useState } from 'react';
import type { PlanResponse, SimActionInput, SimAlert } from '@/api/types';
import { ApiError } from '@/api/client';
import { newIdempotencyKey } from '@/api/idempotency';
import { usePickup, useSimulation, weekDistance } from '@/api/operations-hooks';
import { useTheme } from '@/app/theme-context';
import { EChart } from '@/components/charts/EChart';
import { buildPickupOption } from '@/components/charts/operations-options';
import { demandColors } from '@/components/charts/theme';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorCard } from '@/components/ui/error-card';
import { QueryState } from '@/components/ui/query-state';
import { formatINR, formatNumber } from '@/lib/format';
import { LiveKpis } from './kpis';
import { AlertActions, type ActionChoice } from './alert-actions';
import { usePlayback } from './playback';

export function LiveSession({
  plan,
  sessionId,
  onSession,
}: {
  plan: PlanResponse;
  sessionId: string;
  onSession: (id: string) => void;
}) {
  const { resolvedTheme } = useTheme();
  const meta = useMeta();
  const simulation = useSimulation(plan.plan_id, sessionId, onSession);
  const { session, clock, alerts, timeline, action, preview } = simulation;
  const current = session.data;
  const [selected, setSelected] = useState('');
  const line =
    plan.lines.find((item) => item.line_id === selected) ?? plan.lines[0];
  const pickup = usePickup(
    current,
    line?.product_id ?? '',
    line?.travel_week ?? '',
  );
  const step = current
    ? weekDistance(current.start_week, current.current_week)
    : 0;
  const last = current ? weekDistance(current.start_week, current.end_week) : 0;
  const busy =
    clock.isPending ||
    action.isPending ||
    preview.isPending ||
    session.isFetching;
  const { mutate: moveClock } = clock;
  const advance = useCallback(() => moveClock(step + 1), [moveClock, step]);
  const playback = usePlayback(
    advance,
    busy || Boolean(clock.error || action.error),
    current?.status === 'finished' || Boolean(clock.error || action.error),
  );
  const seek = (target: number | 'start') => {
    playback.pause();
    action.reset();
    preview.reset();
    clock.mutate(target);
  };
  const actionBody = (
    alert: SimAlert,
    accept: boolean,
    choice?: ActionChoice,
  ): SimActionInput => ({
    alert_id: alert.alert_id,
    action: accept ? alert.recommended_action : 'hold',
    parameters:
      accept && choice?.multiplier !== undefined
        ? { price_multiplier: choice.multiplier }
        : null,
    expected_version: current?.version ?? null,
    allow_budget_overrun: Boolean(accept && choice?.allowOverrun),
  });
  const requestPreview = (alert: SimAlert, choice: ActionChoice) => {
    playback.pause();
    action.reset();
    preview.mutate(actionBody(alert, true, choice));
  };
  const respond = (alert: SimAlert, accept: boolean, choice?: ActionChoice) => {
    playback.pause();
    preview.reset();
    action.mutate({
      body: actionBody(alert, accept, choice),
      key: newIdempotencyKey(),
    });
  };
  const stale = [action.error, preview.error].some(
    (error) => error instanceof ApiError && error.status === 409,
  );
  // A preview is only valid for the session revision it was computed against.
  const currentPreview =
    preview.data && preview.data.version === current?.version
      ? preview.data
      : undefined;
  return (
    <div className="space-y-5">
      {!sessionId && !current && !clock.isPending && (
        <Button onClick={() => seek('start')}>Start session</Button>
      )}
      {clock.error && (
        <ErrorCard
          error={clock.error}
          retry={() => seek(clock.variables ?? 'start')}
          retryLabel="Retry simulation"
        />
      )}
      {session.error && (
        <ErrorCard
          error={session.error}
          retry={() => void session.refetch()}
          retryLabel="Retry session"
        />
      )}
      {clock.isPending && !current && (
        <QueryState
          label="simulation"
          error={null}
          retry={() => seek('start')}
        />
      )}
      {current && (
        <>
          <Card className="space-y-4 p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-xl font-bold">
                Week {formatNumber(step + 1)} of {formatNumber(last + 1)} ·{' '}
                {current.current_week}
              </h2>
              <Button
                variant="outline"
                size="sm"
                disabled={meta.isPending}
                onClick={() =>
                  downloadSnapshot(
                    `optivoyage-session-${current.session_id}.json`,
                    {
                      session: current,
                      alerts: alerts.data,
                      timeline: timeline.data,
                    },
                    meta.data,
                  )
                }
              >
                Download JSON
              </Button>
              <Badge
                variant={current.status === 'finished' ? 'success' : 'info'}
              >
                {current.status === 'finished'
                  ? 'Session complete'
                  : 'Simulated market'}
              </Badge>
            </div>
            <label className="grid gap-2 text-sm font-medium">
              Simulation week
              <input
                type="range"
                min={step}
                max={last}
                step={1}
                value={step}
                disabled={busy || current.status === 'finished'}
                aria-valuetext={`Week ${formatNumber(step + 1)} of ${formatNumber(last + 1)}`}
                className="w-full accent-primary focus-visible:outline-2 focus-visible:outline-ring"
                onChange={(event) => seek(Number(event.target.value))}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                disabled={
                  playback.reduced ||
                  current.status === 'finished' ||
                  Boolean(clock.error || action.error) ||
                  (busy && !playback.playing)
                }
                onClick={playback.toggle}
              >
                {playback.playing ? 'Pause' : 'Play'}
              </Button>
              <Button
                disabled={busy || current.status === 'finished'}
                onClick={() => seek(step + 1)}
              >
                Advance 1 week
              </Button>
              <Button
                variant="outline"
                disabled={busy || current.status === 'finished'}
                onClick={() => seek(last)}
              >
                Advance to end
              </Button>
            </div>
            {playback.reduced && (
              <p className="text-sm text-subtle">
                Reduced motion is enabled. Use Advance 1 week or the week
                selector to advance manually.
              </p>
            )}
            <p className="text-xs text-subtle">
              Play advances every 1.5 seconds. The clock moves forward only.
              This session is saved in the URL; reload to resume. Starting the
              same plan and seed resumes its existing session.
            </p>
          </Card>
          <LiveKpis session={current} />
          {stale ? (
            <p role="alert" className="text-sm text-warning">
              The session moved on; review the updated state before acting
              again.
            </p>
          ) : (
            <>
              {action.error && (
                <ErrorCard
                  error={action.error}
                  retry={() => {
                    if (action.variables) action.mutate(action.variables);
                  }}
                  retryLabel="Retry action"
                />
              )}
              {preview.error && (
                <ErrorCard
                  error={preview.error}
                  retry={() => {
                    if (preview.variables) preview.mutate(preview.variables);
                  }}
                  retryLabel="Retry preview"
                />
              )}
            </>
          )}
          {action.data && !action.error && (
            <p role="status" className="text-sm text-success">
              {action.data.message}
            </p>
          )}
          <Card className="min-w-0 p-5">
            <h2 className="mb-4 font-display text-xl font-bold">
              Booking pickup
            </h2>
            <label className="grid gap-2 text-sm font-medium">
              Inventory item
              <select
                className="h-10 min-w-0 rounded-md border bg-card px-3 focus-visible:outline-2 focus-visible:outline-ring"
                value={line?.line_id ?? ''}
                onChange={(event) => setSelected(event.target.value)}
              >
                {plan.lines.map((item) => (
                  <option key={item.line_id} value={item.line_id}>
                    {item.product_name} · {item.travel_week}
                  </option>
                ))}
              </select>
            </label>
            <p className="mt-3 text-xs text-subtle">
              Cumulative bookings compared with the original P25/P50/P75 pickup
              forecast and updated forecast at each observed week.
            </p>
            {pickup.data ? (
              pickup.data.weeks.length ? (
                <EChart
                  height={350}
                  ariaLabel="Booking pickup and forecast bands"
                  summary="Bookings on hand and updated forecast in units against expected P25 to P75 bands. The vertical marker is the current simulation week."
                  option={buildPickupOption(
                    pickup.data,
                    line!.travel_week,
                    current.current_week,
                    demandColors(resolvedTheme),
                  )}
                />
              ) : (
                <EmptyState
                  title="No pickup observations"
                  description="Advance the clock or choose another inventory item."
                />
              )
            ) : (
              <QueryState
                label="pickup"
                error={pickup.error}
                retry={() => void pickup.refetch()}
              />
            )}
          </Card>
          <div className="grid min-w-0 gap-5 xl:grid-cols-2">
            <Card className="min-w-0 p-5">
              <h2 className="mb-4 font-display text-xl font-bold">
                Operational alerts
              </h2>
              {alerts.data ? (
                alerts.data.length ? (
                  <ul className="space-y-4">
                    {alerts.data.map((alert) => (
                      <li
                        key={alert.alert_id}
                        data-alert-id={alert.alert_id}
                        className="rounded-lg border p-4"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              downloadSnapshot(
                                `optivoyage-session-${current.session_id}.json`,
                                {
                                  session: current,
                                  alerts: alerts.data,
                                  timeline: timeline.data,
                                },
                                meta.data,
                              )
                            }
                          >
                            Download JSON
                          </Button>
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
                          <span className="text-xs text-subtle">
                            {alert.week}
                          </span>
                        </div>
                        <h3 className="mt-3 text-sm font-semibold">
                          {alert.product_name} · {alert.travel_week}
                        </h3>
                        <p className="mt-2 text-sm">{alert.message}</p>
                        <p className="mt-2 text-sm text-subtle">
                          Recommended:{' '}
                          {alert.recommended_action.replaceAll('_', ' ')} ·
                          Expected profit impact{' '}
                          {formatINR(alert.expected_impact)}
                        </p>
                        {alert.status === 'open' &&
                        alert.week === current.current_week ? (
                          <AlertActions
                            alert={alert}
                            busy={busy}
                            preview={
                              currentPreview?.alert_id === alert.alert_id
                                ? currentPreview
                                : undefined
                            }
                            onPreview={requestPreview}
                            onCancelPreview={preview.reset}
                            respond={respond}
                          />
                        ) : alert.status === 'open' ? (
                          <p className="mt-3 text-xs text-subtle">
                            Historical alert — actions are available only in the
                            week raised.
                          </p>
                        ) : null}
                        <Button
                          className="mt-2"
                          size="sm"
                          variant="ghost"
                          onClick={() => {
                            const item = plan.lines.find(
                              (candidate) =>
                                candidate.product_id === alert.product_id &&
                                candidate.travel_week === alert.travel_week,
                            );
                            if (item) setSelected(item.line_id);
                          }}
                        >
                          View pickup
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState
                    title="No alerts yet"
                    description="Advance through the season to reveal pickup changes and inventory recommendations."
                  />
                )
              ) : (
                <QueryState
                  label="alerts"
                  error={alerts.error}
                  retry={() => void alerts.refetch()}
                />
              )}
            </Card>
            <Card className="min-w-0 p-5">
              <h2 className="mb-4 font-display text-xl font-bold">
                Event timeline
              </h2>
              {timeline.data ? (
                timeline.data.length ? (
                  <ol
                    aria-label="Simulation events"
                    className="max-h-[640px] space-y-3 overflow-y-auto"
                  >
                    {[...timeline.data].reverse().map((event, index) => (
                      <li
                        key={`${event.week}-${index}`}
                        className="border-l-2 pl-4"
                      >
                        <p className="text-xs text-subtle">
                          {event.week} · {event.kind}
                        </p>
                        <p className="mt-1 text-sm">{event.message}</p>
                        {(event.units !== null || event.amount !== null) && (
                          <p className="mt-1 font-mono text-xs text-subtle">
                            {event.units !== null
                              ? `${formatNumber(event.units)} units`
                              : ''}
                            {event.amount !== null
                              ? ` ${formatINR(event.amount)}`
                              : ''}
                          </p>
                        )}
                      </li>
                    ))}
                  </ol>
                ) : (
                  <EmptyState
                    title="No events yet"
                    description="Bookings, alerts and your actions will appear here as the simulation advances."
                  />
                )
              ) : (
                <QueryState
                  label="timeline"
                  error={timeline.error}
                  retry={() => void timeline.refetch()}
                />
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
