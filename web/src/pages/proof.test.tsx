import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import type { Job, JobAccepted } from '@/api/types';
import { usePlanningStore } from '@/api/planning-store';
import { renderWorkspace } from '@/test/render-workspace';
import {
  defaultBacktestRequest,
  mockBacktest,
} from '@/mocks/operations-fixtures';
import { problem } from '@/mocks/handlers';
import { freeMeta } from '@/mocks/fixtures';
import { server } from '@/mocks/node';
import { formatINR } from '@/lib/format';
import * as csv from '@/lib/csv';
import * as downloads from '@/lib/download';
import {
  compareNewsvendor,
  summarizeBacktest,
} from '@/components/proof/summary';
import Proof from './proof';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openProof() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return Object.assign(cache, renderWorkspace('/app/proof', Proof, cache));
}
describe('Proof', () => {
  beforeEach(() =>
    server.use(
      http.get('*/api/v1/backtests/latest', () =>
        problem(404, 'Not found', 'No report yet.'),
      ),
    ),
  );
  it('disables fresh backtests with the reason when the server restricts them', async () => {
    server.use(http.get('*/api/v1/meta', () => HttpResponse.json(freeMeta)));
    const create = vi.spyOn(api, 'createBacktest');
    openProof();
    const note = await screen.findByRole('note', {
      name: 'Fresh backtests unavailable',
    });
    expect(note).toHaveTextContent(
      freeMeta.capabilities.fresh_backtest?.reason ?? 'missing reason',
    );
    expect(note).toHaveTextContent('Use the precomputed results.');
    expect(screen.getByRole('button', { name: 'Run backtest' })).toBeDisabled();
    expect(create).not.toHaveBeenCalled();
  });
  it('identifies the tiny simulated report and links to the published evaluation', async () => {
    server.use(
      http.get('*/api/v1/meta', () =>
        HttpResponse.json({
          ...freeMeta,
          dataset: { ...freeMeta.dataset, preset: 'tiny' },
        }),
      ),
      http.get('*/api/v1/backtests/latest', () =>
        HttpResponse.json(mockBacktest(defaultBacktestRequest)),
      ),
    );
    openProof();
    expect(
      await screen.findByText('Synthetic market twin · tiny preset'),
    ).toBeVisible();
    expect(screen.getByText(/Demo-scale backtest/)).toBeVisible();
    expect(
      screen.getByRole('link', { name: 'published benchmark methodology' }),
    ).toHaveAttribute('href', '/#proof');
    expect(screen.getByText(/Seed 42 · Decision lead/)).toBeVisible();
    expect(
      screen.getByRole('table', { name: 'Seasonal newsvendor comparison' }),
    ).toBeVisible();
  });

  it('resumes a submitted job after remount and shows expiry when the job is gone', async () => {
    const create = vi.spyOn(api, 'createBacktest');
    const jobStatus = vi.spyOn(api, 'job');
    vi.spyOn(Date, 'now').mockReturnValue(Date.now());
    const first = openProof();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Run backtest' }),
    );
    await screen.findByRole('region', { name: 'Backtest progress' });
    const accepted = (await create.mock.results[0]!.value) as JobAccepted;
    first.unmount();
    jobStatus.mockClear();
    const restored = openProof();
    await screen.findByRole('region', { name: 'Backtest progress' });
    await waitFor(() =>
      expect(jobStatus).toHaveBeenCalledWith(
        accepted.job_id,
        expect.any(AbortSignal),
      ),
    );
    expect(create).toHaveBeenCalledOnce();
    server.use(
      http.get('*/api/v1/jobs/:job_id', () =>
        problem(404, 'Job not found', 'Job expired.'),
      ),
    );
    await restored.invalidateQueries({ queryKey: ['job'] });
    await screen.findByText(
      'Expired. The job is no longer available on the demo server.',
    );
    expect(screen.getByRole('button', { name: 'Run again' })).toBeEnabled();
  });

  it('reports a signed profit delta and paired worst-5% seasonal profit changes', async () => {
    const report = mockBacktest(defaultBacktestRequest);
    const template = report.results[0]!;
    report.results = [
      {
        ...template,
        season: 'diwali_2024',
        strategy: 'optivoyage',
        realized_profit: 90,
        cvar_95: -20,
      },
      {
        ...template,
        season: 'diwali_2024',
        strategy: 'newsvendor_greedy',
        realized_profit: 120,
        cvar_95: -15,
      },
      {
        ...template,
        season: 'christmas_2024',
        strategy: 'optivoyage',
        realized_profit: 80,
        cvar_95: 6,
      },
      {
        ...template,
        season: 'christmas_2024',
        strategy: 'newsvendor_greedy',
        realized_profit: 60,
        cvar_95: 10,
      },
    ];
    server.use(
      http.get('*/api/v1/backtests/latest', () => HttpResponse.json(report)),
    );
    openProof();
    const table = await screen.findByRole('table', {
      name: 'Seasonal newsvendor comparison',
    });
    expect(screen.getByText('−₹10.00')).toBeInTheDocument();
    expect(screen.getByText('1 of 2')).toBeInTheDocument();
    expect(
      within(table).getByRole('row', { name: /Diwali 2024/ }),
    ).toHaveTextContent('+₹5.00');
    expect(
      within(table).getByRole('row', { name: /Christmas 2024/ }),
    ).toHaveTextContent('+₹4.00');
    report.results.pop();
    expect(compareNewsvendor(report)).toMatchObject({
      totalDelta: null,
      comparedSeasons: 1,
    });
  });

  it('cancels a backtest while polling and keeps the previous report', async () => {
    const create = vi.spyOn(api, 'createBacktest');
    const report = mockBacktest({
      ...defaultBacktestRequest,
      decision_lead_weeks: 8,
    });
    server.use(
      http.get('*/api/v1/backtests/latest', () => HttpResponse.json(report)),
    );
    vi.spyOn(Date, 'now').mockReturnValue(Date.now());
    openProof();
    await screen.findByRole('table', { name: 'Strategy summary' });
    expect(
      screen.getByText(/8 weeks before the first travel Monday/),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    const progress = await screen.findByRole('region', {
      name: 'Backtest progress',
    });
    expect(
      within(progress).getByText('Polling every second'),
    ).toBeInTheDocument();
    await userEvent.click(
      within(progress).getByRole('button', { name: 'Cancel' }),
    );
    await screen.findByText(
      'Backtest cancelled. Run again to create a new report.',
    );
    expect(
      screen.getByRole('table', { name: 'Strategy summary' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run backtest' })).toBeEnabled();
    const accepted = (await create.mock.results[0]!.value) as JobAccepted;
    expect((await api.job(accepted.job_id)).status).toBe('canceled');
  });
  it('shows a failed comparison and allows another run', async () => {
    const create = vi.spyOn(api, 'createBacktest');
    const getJob = vi.spyOn(api, 'job');
    const cache = openProof();
    await screen.findByRole('heading', { name: 'Run the backtest' });
    await userEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    await screen.findByRole('region', { name: 'Backtest progress' });
    await waitFor(() => expect(getJob).toHaveBeenCalled());
    const queued = (await getJob.mock.results[0]!.value) as Job;
    getJob.mockResolvedValue({
      ...queued,
      status: 'failed',
      error: {
        type: 'about:blank',
        status: 503,
        title: 'Comparison failed',
        detail: 'Forecast data unavailable.',
      },
    });
    await cache.invalidateQueries({ queryKey: ['job'] });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Forecast data unavailable.',
    );
    expect(
      screen.getByRole('button', { name: 'Retry backtest' }),
    ).toBeEnabled();
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry backtest' }),
    );
    await waitFor(() => expect(create).toHaveBeenCalledTimes(2));
  });
  it('shows the latest simulated report, highlights OptiVoyage and computes its share of oracle', async () => {
    const report = mockBacktest(defaultBacktestRequest);
    // An inconsistent stored summary must not change shares derived from seasonal evidence.
    report.summary = report.summary.map((row) => ({
      ...row,
      share_of_oracle: 0.1,
    }));
    server.use(
      http.get('*/api/v1/backtests/latest', () => HttpResponse.json(report)),
    );
    openProof();
    expect(
      await screen.findByText(
        'Simulated market — results until TBO data is connected',
      ),
    ).toBeInTheDocument();
    const table = await screen.findByRole('table', {
      name: 'Strategy summary',
    });
    const row = within(table).getByRole('row', { name: /OptiVoyage/ });
    expect(row).toHaveClass('bg-coral-tint');
    expect(
      within(table).getByText('Oracle (hindsight, not deployable)'),
    ).toBeInTheDocument();
    expect(within(row).getByText('80.0%')).toBeInTheDocument();
    expect(screen.getByLabelText('Seasons used')).toHaveTextContent(
      'Diwali 2024',
    );
    expect(
      screen.getByText(/12 weeks before the first travel Monday/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Decisions use the information available at the time/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: 'Strategy profit comparison' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', {
        name: 'Realized unsold inventory cost versus lost sales',
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'How we test' }),
    ).toBeInTheDocument();
  });
  it('downloads the raw report and raw seasonal INR results with matching methodology parameters', async () => {
    const report = mockBacktest({
      ...defaultBacktestRequest,
      budget: 25_000_000,
      seed: 23,
      decision_lead_weeks: 8,
    });
    const snapshot = vi
      .spyOn(downloads, 'downloadSnapshot')
      .mockImplementation(() => undefined);
    const exportCsv = vi
      .spyOn(csv, 'downloadCsv')
      .mockImplementation(() => undefined);
    server.use(
      http.get('*/api/v1/backtests/latest', () => HttpResponse.json(report)),
    );
    openProof();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Download report (JSON)' }),
    );
    expect(snapshot).toHaveBeenCalledWith(
      'optivoyage-backtest-report.json',
      report,
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Download results (CSV)' }),
    );
    const [filename, contents] = exportCsv.mock.calls[0]!;
    expect(filename).toBe('optivoyage-backtest-results.csv');
    expect(contents.charCodeAt(0)).toBe(0xfeff);
    const rows = contents.slice(1).split('\r\n');
    expect(rows.slice(0, 8)).toEqual([
      '"Simulation","Simulated data · dataset details unavailable"',
      '"Budget (INR)",25000000',
      '"Seed",23',
      '"Decision lead (weeks)",8',
      [
        '"Seasons"',
        ...report.request.seasons.map((season) => `"${season}"`),
      ].join(','),
      [
        '"Strategies"',
        ...report.request.strategies.map((strategy) => `"${strategy}"`),
      ].join(','),
      '"Risk aversion",0.5',
      `"Generated at","${report.generated_at}"`,
    ]);
    const first = report.results[0]!;
    expect(rows[10]).toContain(
      `"${first.strategy}","${first.season}",${first.spend},${first.realized_profit},`,
    );
    expect(rows.slice(10)).toHaveLength(report.results.length);
    expect(contents).not.toContain('₹');

    const disclosure = screen.getByText('Methodology');
    await userEvent.click(disclosure);
    const methodology = within(disclosure.closest('details')!);
    expect(methodology.getByText('8 weeks')).toBeVisible();
    expect(methodology.getByText(report.generated_at)).toBeVisible();
    expect(
      methodology.getByText(/divides a strategy’s total realized profit/),
    ).toBeVisible();
    expect(
      methodology.getByText(/hindsight and cannot be deployed/),
    ).toBeVisible();
    expect(methodology.getByText(/negative of CVaR₉₅ loss/)).toBeVisible();
  });

  it('shows mean worst-5% profit across seasons with CVaR', async () => {
    const report = mockBacktest(defaultBacktestRequest);
    const [firstSeason, secondSeason] = report.request.seasons;
    report.results = report.results.map((row) => {
      if (row.strategy === 'oracle') return { ...row, cvar_95: null };
      if (row.strategy !== 'optivoyage') return row;
      if (row.season === firstSeason) return { ...row, cvar_95: -8_000_000 };
      if (row.season === secondSeason) return { ...row, cvar_95: -8_400_000 };
      return { ...row, cvar_95: null };
    });
    server.use(
      http.get('*/api/v1/backtests/latest', () => HttpResponse.json(report)),
    );
    openProof();

    const table = within(
      await screen.findByRole('table', { name: 'Strategy summary' }),
    );
    const header = table.getByRole('columnheader', {
      name: 'Worst-5% avg profit',
    });
    const columnIndex = table.getAllByRole('columnheader').indexOf(header);
    const optivoyage = table.getByRole('row', { name: /OptiVoyage/ });
    const oracle = table.getByRole('row', { name: /^Oracle/ });
    expect(
      within(optivoyage).getAllByRole('cell')[columnIndex - 1],
    ).toHaveTextContent(formatINR(8_200_000));
    expect(
      within(oracle).getAllByRole('cell')[columnIndex - 1],
    ).toHaveTextContent('Unavailable');
    expect(
      screen.getByText(
        /Worst-5% profit averages the lowest simulated profits for each season/,
      ),
    ).toBeInTheDocument();
  });

  it('runs an equal-budget seeded backtest through job progress and replaces the latest report', async () => {
    usePlanningStore.setState({ budget: 25_000_000 });
    const create = vi.spyOn(api, 'createBacktest');
    const now = Date.now();
    const cache = openProof();
    await screen.findByRole('heading', { name: 'Run the backtest' });
    await userEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    await screen.findByRole('region', { name: 'Backtest progress' });
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ budget: 25_000_000, seed: 42 }),
        expect.any(String),
      ),
    );
    expect(create.mock.calls[0]?.[0]).not.toHaveProperty('seasons');
    expect(screen.getByRole('button', { name: 'Run backtest' })).toBeDisabled();
    vi.spyOn(Date, 'now').mockReturnValue(now + 5000);
    await cache.invalidateQueries({ queryKey: ['job'] });
    await waitFor(() =>
      expect(screen.getByRole('row', { name: /OptiVoyage/ })).toHaveTextContent(
        formatINR(
          mockBacktest({
            ...defaultBacktestRequest,
            budget: 25_000_000,
          }).summary.find((row) => row.strategy === 'optivoyage')!
            .total_realized_profit,
        ),
      ),
    );
    expect(
      screen.getByRole('region', { name: 'Backtest progress' }),
    ).toHaveTextContent('succeeded');
  });
  it('handles missing reports, empty seasons and unavailable oracle shares', async () => {
    server.use(
      http.get('*/api/v1/backtests/latest', () =>
        problem(404, 'Not found', 'No report yet.'),
      ),
    );
    const cache = openProof();
    await screen.findByRole('heading', { name: 'Run the backtest' });
    const report = mockBacktest(defaultBacktestRequest);
    server.use(
      http.get('*/api/v1/backtests/latest', () =>
        HttpResponse.json({ ...report, results: [], summary: [] }),
      ),
    );
    await cache.invalidateQueries({ queryKey: ['backtest', 'latest'] });
    await screen.findByRole('heading', { name: 'No seasonal results' });
    const noOracle = {
      ...report,
      results: report.results.filter((row) => row.strategy !== 'oracle'),
    };
    expect(
      summarizeBacktest(noOracle).every((row) => row.share_of_oracle === null),
    ).toBe(true);
  });
  it('retries latest-report errors and creation errors', async () => {
    server.use(
      http.get(
        '*/api/v1/backtests/latest',
        () => problem(503, 'Unavailable', 'Report retry.'),
        { once: true },
      ),
      http.post(
        '*/api/v1/backtests',
        () => problem(503, 'Unavailable', 'Creation retry.'),
        { once: true },
      ),
    );
    openProof();
    expect(await screen.findByRole('alert')).toHaveTextContent('Report retry.');
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry latest backtest' }),
    );
    await screen.findByRole('heading', { name: 'Run the backtest' });
    await userEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Creation retry.',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry backtest' }),
    );
    await screen.findByRole('region', { name: 'Backtest progress' });
  });
});
