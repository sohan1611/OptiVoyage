import { expect, test } from '@playwright/test';
import type { components } from '../../src/api/schema';
type BacktestReport = components['schemas']['BacktestReport'];
type Job = components['schemas']['Job'];
type JobAccepted = components['schemas']['JobAccepted'];
type SimAlert = components['schemas']['SimAlert'];
type SimSession = components['schemas']['SimSession'];

test('backtest uses supported seasons and completes, or cancels a long-running comparison', async ({
  page,
}) => {
  test.setTimeout(300_000);
  await page.goto('/app/proof');
  const acceptedResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith('/api/v1/backtests') &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Run backtest', exact: true }).click();
  const response = await acceptedResponse;
  expect(response.status()).toBe(202);
  expect(response.request().postDataJSON()).not.toHaveProperty('seasons');
  const accepted = (await response.json()) as JobAccepted;
  const progress = page.getByRole('region', { name: 'Backtest progress' });
  await expect(progress).toBeVisible();
  // Leave time for five strategies on the tiny dataset before cancelling.
  const deadline = Date.now() + 180_000;
  let job: Job;
  for (;;) {
    const status = await page.request.get(accepted.status_url);
    expect(status.status()).toBe(200);
    job = (await status.json()) as Job;
    if (!['queued', 'running'].includes(job.status) || Date.now() >= deadline)
      break;
    await expect(progress.getByRole('progressbar')).toBeVisible();
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  if (job.status === 'queued' || job.status === 'running') {
    const cancelling = page.waitForResponse(
      (result) =>
        result.url().endsWith(accepted.status_url) &&
        result.request().method() === 'DELETE',
    );
    await progress.getByRole('button', { name: 'Cancel', exact: true }).click();
    expect([204, 409]).toContain((await cancelling).status());
    const status = await page.request.get(accepted.status_url);
    expect(status.status()).toBe(200);
    job = (await status.json()) as Job;
  }
  expect(['succeeded', 'canceled'], job.error?.detail ?? job.message).toContain(
    job.status,
  );
  if (job.status === 'canceled') {
    await expect(
      page.getByText('Backtest cancelled. Run again to create a new report.'),
    ).toBeVisible();
    return;
  }
  expect(job.result_type).toBe('backtest');
  const result = await page.request.get('/api/v1/backtests/' + job.result_id);
  expect(result.status()).toBe(200);
  const report = (await result.json()) as BacktestReport;
  expect(report.simulated).toBe(true);
  expect(report.request.seasons).toHaveLength(1);
  expect(report.results.length).toBeGreaterThan(0);
  expect([...new Set(report.results.map((row) => row.season))]).toEqual(
    report.request.seasons,
  );
  await expect(
    page.getByRole('table', { name: 'Strategy summary' }),
  ).toBeVisible();
  await expect(page.getByLabel('Seasons used')).toContainText(
    report.request.seasons[0]!.replaceAll('_', ' ').replace(/^\w/, (letter) =>
      letter.toUpperCase(),
    ),
  );
  await expect(
    page.getByRole('img', { name: 'Strategy profit comparison' }),
  ).toBeVisible();
  const latest = await page.request.get('/api/v1/backtests/latest');
  expect(latest.status()).toBe(200);
  expect(await latest.json()).toEqual(report);
  await page.reload();
  await expect(
    page.getByRole('table', { name: 'Strategy summary' }),
  ).toBeVisible();
});

test('session starts, advances to the end, applies a current alert if present, and survives reload', async ({
  page,
}) => {
  await page.goto('/app/live-ops');
  const creating = page.waitForResponse(
    (response) =>
      response.url().endsWith('/api/v1/sim/sessions') &&
      response.request().method() === 'POST',
  );
  await page
    .getByRole('button', { name: 'Start session', exact: true })
    .click();
  const created = await creating;
  expect(created.status()).toBe(201);
  const session = (await created.json()) as SimSession;
  await expect(page).toHaveURL(new RegExp('session=' + session.session_id));
  if (session.status !== 'finished') {
    // The first single-week step opens the start week before the clock moves.
    await page
      .getByRole('button', { name: 'Advance 1 week', exact: true })
      .click();
    await expect(
      page.getByRole('heading', { name: /^Week 2 of / }),
    ).toBeVisible();
    await expect(page.getByText('did not advance')).toHaveCount(0);
    await page
      .getByRole('button', { name: 'Advance to end', exact: true })
      .click();
  }
  await expect(
    page.getByText('Session complete', { exact: true }),
  ).toBeVisible();
  const response = await page.request.get(
    '/api/v1/sim/sessions/' + session.session_id,
  );
  expect(response.status()).toBe(200);
  const finished = (await response.json()) as SimSession;
  expect(finished.current_week).toBe(finished.end_week);
  expect(finished.status).toBe('finished');
  for (const name of [
    'Realized profit',
    'Units sold',
    'Projected unsold',
    'Sell-through to date',
  ]) {
    await expect(page.getByRole('region', { name, exact: true })).toContainText(
      /\d/,
    );
  }
  await expect(
    page.getByRole('img', { name: 'Booking pickup and forecast bands' }),
  ).toBeVisible();
  const alertsResponse = await page.request.get(
    '/api/v1/sim/sessions/' + session.session_id + '/alerts',
  );
  expect(alertsResponse.status()).toBe(200);
  const alerts = (await alertsResponse.json()) as SimAlert[];
  // Previous-week alerts are history: only the final week's open signals can be applied.
  const actionable = alerts.find(
    (alert) => alert.status === 'open' && alert.week === finished.current_week,
  );
  if (actionable) {
    const card = page.locator('[data-alert-id="' + actionable.alert_id + '"]');
    if (actionable.recommended_action === 'reprice') {
      await card
        .getByRole('spinbutton')
        .fill(actionable.kind === 'pickup_surge' ? '1.05' : '0.95');
    }
    await card.getByRole('button', { name: /^Preview / }).click();
    await expect(
      card.getByRole('region', { name: /^Preview for / }),
    ).toBeVisible();
    const applying = page.waitForResponse(
      (result) =>
        result.url().endsWith('/actions') &&
        result.request().method() === 'POST',
    );
    await card.getByRole('button', { name: /^Apply / }).click();
    const applied = await applying;
    expect(applied.status()).toBe(200);
    expect(await applied.json()).toMatchObject({
      alert_id: actionable.alert_id,
      applied: true,
    });
  }
  const events = page.getByRole('list', { name: 'Simulation events' });
  await expect(events.getByRole('listitem').first()).toBeVisible();
  await page.reload();
  await expect(
    page.getByText('Session complete', { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Advance 1 week', exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole('button', { name: 'Advance to end', exact: true }),
  ).toBeDisabled();
  await expect(
    page
      .getByRole('list', { name: 'Simulation events' })
      .getByRole('listitem')
      .first(),
  ).toBeVisible();
  await expect(page).toHaveURL(new RegExp('session=' + session.session_id));
});
