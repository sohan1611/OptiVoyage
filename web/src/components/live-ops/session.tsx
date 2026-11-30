import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { useAssistantInventory } from '@/components/assistant/inventory-context';
import { downloadSnapshot } from '@/lib/download';
import { useMeta } from '@/api/hooks';
import { useCallback, useState, type ReactNode } from 'react';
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
import { Amount } from '@/components/ui/amount';
import { formatNumber } from '@/lib/format';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { InventoryLedgerPanel } from './ledger';
import { LiveKpis } from './kpis';
import type { ActionChoice } from './alert-actions';
import { AlertInbox } from './alert-inbox';
import { usePlayback } from './playback';

export function LiveSession({
  plan,
  planPicker,
  sessionId,
  onSession,
}: {
  plan: PlanResponse;
  planPicker: ReactNode;
  sessionId: string;
  onSession: (id: string) => void;
}) {
  const { resolvedTheme } = useTheme();
  const ops = usePermission('ops:write');
  const meta = useMeta();
  const simulation = useSimulation(plan.plan_id, sessionId, onSession);
  const { session, clock, alerts, timeline, action, preview } = simulation;
  const current = session.data;
  const [selected, setSelected] = useState('');
  const line =
    plan.lines.find((item) => item.line_id === selected) ?? plan.lines[0];
  useAssistantInventory(
    current ? line?.product_id : undefined,
    current ? line?.travel_week : undefined,
    current ? line?.product_name : undefined,
  );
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
    !ops.allowed ||
    clock.isPending ||
    action.isPending ||
    preview.isPending ||
    session.isFetching;
  const { mutate: moveClock } = clock;
  const advance = useCallback(() => moveClock(step + 1), [moveClock, step]);
  const playback = usePlayback(
    advance,
    busy || Boolean(clock.error || action.error),
    !ops.allowed ||
      current?.status === 'finished' ||
      Boolean(clock.error || action.error),
  );
  const seek = (target: number | 'start') => {
    if (!ops.allowed) return;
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
    if (!ops.allowed) return;
    playback.pause();
    action.reset();
    preview.mutate(actionBody(alert, true, choice));
  };
  const respond = (alert: SimAlert, accept: boolean, choice?: ActionChoice) => {
    if (!ops.allowed) return;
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
      <PermissionNotice reason={ops.reason} />
      <div
        data-guided-demo="session-controls"
        className="flex min-w-0 flex-wrap items-start gap-4"
      >
        <div className="w-full min-w-0 sm:max-w-64">{planPicker}</div>
        <div className="max-w-full flex-1">
          <p className="mb-2 text-sm font-medium">Session</p>
          <p className="min-h-10 rounded-md border bg-linen px-3 py-2 text-sm wrap-anywhere text-subtle">
            {sessionId || 'No active session'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2 sm:pt-7">
          {!sessionId && !current && !clock.isPending && (
            <Button disabled={!ops.allowed} onClick={() => seek('start')}>
              Start session
            </Button>
          )}

          {current && (
            <Button
              disabled={busy || current.status === 'finished'}
              onClick={() => seek(step + 1)}
            >
              Advance 1 week
            </Button>
          )}
        </div>
      </div>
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
          <Card appearance="section" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-lg font-semibold tracking-tight">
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
                  !ops.allowed ||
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
                    if (ops.allowed && action.variables)
                      action.mutate(action.variables);
                  }}
                  retryLabel="Retry action"
                />
              )}
              {preview.error && (
                <ErrorCard
                  error={preview.error}
                  retry={() => {
                    if (ops.allowed && preview.variables)
                      preview.mutate(preview.variables);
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
          <Tabs defaultValue="operations" className="min-w-0">
            <h2 className="mb-2 text-lg font-semibold">Simulation timeline</h2>
            <TabsList aria-label="Live Ops views" className="mb-4">
              <TabsTrigger value="operations">Operations</TabsTrigger>
              <TabsTrigger value="ledger">Ledger</TabsTrigger>
            </TabsList>
            <LiveKpis
              session={current}
              week={`${formatNumber(step + 1)} of ${formatNumber(last + 1)}`}
            />
            <TabsContent value="ledger">
              <InventoryLedgerPanel session={current} plan={plan} />
            </TabsContent>
            <TabsContent
              value="operations"
              className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]"
            >
              <Card appearance="section">
                <h2 className="mb-4 text-lg font-semibold tracking-tight">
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
                  Cumulative bookings compared with the original P25/P50/P75
                  pickup forecast and updated forecast at each observed week.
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
              <div className="min-w-0 space-y-5 lg:border-l lg:pl-6">
                <AlertInbox
                  key={current.session_id}
                  sessionId={current.session_id}
                  week={current.current_week}
                  alerts={alerts.data}
                  error={alerts.error}
                  retry={() => void alerts.refetch()}
                  busy={busy}
                  preview={currentPreview}
                  onPreview={requestPreview}
                  onCancelPreview={preview.reset}
                  respond={respond}
                  onPickup={(alert) => {
                    const item = plan.lines.find(
                      (candidate) =>
                        candidate.product_id === alert.product_id &&
                        candidate.travel_week === alert.travel_week,
                    );
                    if (item) setSelected(item.line_id);
                  }}
                />
                <Card appearance="section">
                  <h2 className="mb-4 text-lg font-semibold tracking-tight">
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
                            className="border-b pb-3"
                          >
                            <p className="text-xs text-subtle">
                              {event.week} · {event.kind}
                            </p>
                            <p className="mt-1 text-sm">{event.message}</p>
                            {(event.units !== null ||
                              event.amount !== null) && (
                              <p className="mt-1 font-mono text-xs text-subtle">
                                {event.units !== null
                                  ? `${formatNumber(event.units)} units`
                                  : ''}
                                {event.amount !== null ? (
                                  <>
                                    {' '}
                                    <Amount value={event.amount} />
                                  </>
                                ) : (
                                  ''
                                )}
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
            </TabsContent>
          </Tabs>
        </>
      )}
    </div>
  );
}
