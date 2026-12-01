import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { demoRoleHeader } from '@/api/identity';
import * as downloads from '@/lib/download';
import { mockPlan } from '@/mocks/fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import { plans } from '@/mocks/optimizer-fixtures';
import { renderWorkspace } from '@/test/render-workspace';
import { PlanDownloads } from './plan-downloads';

function openDownloads() {
  const plan = mockPlan({ budget: 25_000_000 });
  plans.set(plan.plan_id, plan);
  renderWorkspace(
    '/app/optimizer',
    () => <PlanDownloads plan={plan} />,
    new QueryClient(),
  );
}

describe('Plan report downloads', () => {
  it('downloads the authenticated PDF blob under the attachment filename', async () => {
    const save = vi
      .spyOn(downloads, 'downloadBlob')
      .mockImplementation(() => undefined);
    let finish = () => {};
    const response = new Promise<void>((resolve) => {
      finish = resolve;
    });
    let requestedRole: string | null = null;
    server.use(
      http.get('*/api/v1/plans/:plan_id/report.pdf', async ({ request }) => {
        requestedRole = request.headers.get(demoRoleHeader);
        await response;
        return new HttpResponse('%PDF-demo', {
          headers: {
            'Content-Type': 'application/pdf',
            'Content-Disposition':
              "attachment; filename=summary.pdf; filename*=UTF-8''executive%20summary.pdf",
          },
        });
      }),
    );
    openDownloads();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Executive summary (PDF)' }),
    );
    expect(screen.getByRole('status')).toHaveTextContent(
      'Preparing executive summary',
    );
    expect(
      await screen.findByRole('button', { name: 'Detailed workbook (XLSX)' }),
    ).toBeDisabled();
    finish();
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith(
        'executive summary.pdf',
        expect.objectContaining({ type: 'application/pdf' }),
      ),
    );
    expect(requestedRole).toBe('buyer');
  });

  it('shows the workbook error and retries the same format', async () => {
    const save = vi
      .spyOn(downloads, 'downloadBlob')
      .mockImplementation(() => undefined);
    server.use(
      http.get(
        '*/api/v1/plans/:plan_id/report.xlsx',
        () =>
          problem(
            503,
            'Unavailable',
            'Workbook export is temporarily unavailable.',
          ),
        { once: true },
      ),
    );
    openDownloads();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Detailed workbook (XLSX)' }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Workbook export is temporarily unavailable.',
    );
    expect(save).not.toHaveBeenCalled();
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry report download' }),
    );
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith(
        expect.stringMatching(/\.xlsx$/),
        expect.objectContaining({
          type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        }),
      ),
    );
  });
});
