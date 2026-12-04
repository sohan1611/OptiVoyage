import { quoteDeadline } from '@/lib/order-deadline';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import {
  accessTokenKey,
  demoRoleHeader,
  demoRoleKey,
  setDemoRole,
} from '@/api/identity';
import { createAppRouter } from '@/app/router';
import { Providers } from '@/app/providers';
import { mockPlan } from '@/mocks/fixtures';
import { mockMe, mockProblem } from '@/mocks/identity';
import { server } from '@/mocks/node';
import { plans } from '@/mocks/optimizer-fixtures';

const testBudget = 50_000_000;
const draftButton = 'Create drafts from selected plan';
const user = () => userEvent.setup();

async function open(path = '/app/orders') {
  const router = createAppRouter(
    createMemoryHistory({ initialEntries: [path] }),
  );
  await router.load();
  render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  );
  return router;
}

async function clickAccount(visitor: ReturnType<typeof user>) {
  await visitor.click(
    screen.getByRole('button', { name: 'Account and appearance' }),
  );
  return within(await screen.findByRole('menu'));
}

async function changeRole(visitor: ReturnType<typeof user>, label: string) {
  const menu = await clickAccount(visitor);
  await visitor.click(await menu.findByRole('menuitemradio', { name: label }));
  await waitFor(() =>
    expect(screen.queryByRole('menu')).not.toBeInTheDocument(),
  );
}

async function orderForApproval(visitor: ReturnType<typeof user>) {
  const list = within(
    await screen.findByRole('table', { name: 'Procurement orders' }),
  );
  const row = list
    .getAllByRole('row')
    .find((row) => within(row).queryByRole('cell', { name: 'Yes' }))!;
  const link = within(row).getByRole('link');
  const supplier = link.textContent;
  await visitor.click(link);
  return {
    sheet: within(await screen.findByRole('dialog', { name: supplier })),
    supplier,
  };
}

async function openPlan() {
  const plan = mockPlan({ budget: testBudget });
  plans.set(plan.plan_id, plan);
  await open('/app/orders?plan=' + plan.plan_id);
  await waitFor(() =>
    expect(screen.getByRole('button', { name: draftButton })).toBeEnabled(),
  );
  return plan;
}

describe('procurement workspace', () => {
  it('switches the demo role, refreshes requests with the new header, and disables restricted actions', async () => {
    const seen: string[] = [];
    server.use(
      http.get('*/api/v1/me', ({ request }) => {
        seen.push(request.headers.get(demoRoleHeader) ?? '');
        return HttpResponse.json(mockMe(request));
      }),
    );
    const visitor = user();
    await openPlan();
    const account = await clickAccount(visitor);
    expect(
      await account.findByText('Demo identity — not authentication'),
    ).toBeVisible();
    expect(account.getByText('Tenant demo')).toBeVisible();
    await visitor.click(
      account.getByRole('menuitemradio', { name: 'Analyst' }),
    );
    await screen.findByText(
      'Your role does not have permission to draft or submit procurement orders.',
    );
    expect(screen.getByRole('button', { name: draftButton })).toBeDisabled();
    expect(seen).toEqual(['buyer', 'analyst']);
    expect(localStorage.getItem(demoRoleKey)).toBe('analyst');
    expect(await api.me()).toMatchObject({
      user: 'demo-analyst',
      role: 'analyst',
    });
  });

  it('keeps a token in session storage and prompts for sign-in after an unrelated request returns 401', async () => {
    const credential = 'fixture-credential';
    let accepted = true;
    const signed = (request: Request) =>
      accepted &&
      request.headers.get('authorization') === 'Bearer ' + credential &&
      !request.headers.has(demoRoleHeader);
    const unauthorized = () =>
      mockProblem(401, 'Unauthorized', 'Sign in with a valid access token.');
    server.use(
      http.get('*/api/v1/me', ({ request }) =>
        signed(request)
          ? HttpResponse.json({
              ...mockMe(request),
              tenant: 'test-workspace',
              user: 'test-buyer',
              auth_mode: 'token',
              signed_in: true,
              demo_identity: false,
            })
          : unauthorized(),
      ),
      http.get('*/api/v1/orders', ({ request }) =>
        signed(request) ? HttpResponse.json({ items: [] }) : unauthorized(),
      ),
    );
    const visitor = user();
    await open();
    await visitor.click(await screen.findByRole('button', { name: 'Sign in' }));
    const signIn = within(
      await screen.findByRole('dialog', { name: 'Sign in with access token' }),
    );
    const token = signIn.getByLabelText('Access token');
    expect(token).toHaveAttribute('type', 'password');
    await visitor.type(token, credential);
    await visitor.click(signIn.getByRole('button', { name: 'Sign in' }));
    await screen.findByText('No orders match these filters');
    expect(sessionStorage.getItem(accessTokenKey)).toBe(credential);
    expect(localStorage.getItem(accessTokenKey)).toBeNull();
    const account = await clickAccount(visitor);
    expect(await account.findByText('test-buyer · Buyer')).toBeVisible();
    expect(account.getByText('Tenant test-workspace')).toBeVisible();
    expect(account.getByRole('menuitem', { name: 'Sign out' })).toBeVisible();
    await visitor.keyboard('{Escape}');
    accepted = false;
    await visitor.selectOptions(screen.getByLabelText('Order state'), 'draft');
    expect(
      await screen.findByRole('button', { name: 'Sign in again' }),
    ).toBeVisible();
    expect(sessionStorage.getItem(accessTokenKey)).toBeNull();
    expect(
      screen.queryByText('No orders match these filters'),
    ).not.toBeInTheDocument();
  });

  it('drafts the selected plan, submits as buyer, and approves as another role with verified audit history', async () => {
    const visitor = user();
    const plan = await openPlan();
    const draft = vi.spyOn(api, 'draftOrders');
    const transition = vi.spyOn(api, 'transitionOrder');
    await visitor.click(screen.getByRole('button', { name: draftButton }));
    const { sheet, supplier } = await orderForApproval(visitor);
    expect(draft.mock.calls[0]?.[0]).toBe(plan.plan_id);
    expect(draft.mock.calls[0]?.[1]).toBeTruthy();
    expect(sheet.getByText(/Supplier submission is disabled/)).toBeVisible();
    expect(
      sheet.getByText('Approvers and admins can view the audit history.'),
    ).toBeVisible();
    await visitor.click(sheet.getByRole('button', { name: 'Submit' }));
    await sheet.findByText('Pending approval');
    expect(transition.mock.calls[0]?.[2].expected_version).toBe(1);
    expect(sheet.getByRole('button', { name: 'Approve' })).toBeDisabled();
    await visitor.click(
      sheet.getByRole('button', { name: 'Close procurement order' }),
    );
    await changeRole(visitor, 'Approver');
    await visitor.selectOptions(
      screen.getByLabelText('Order state'),
      'pending_approval',
    );
    await visitor.click(await screen.findByRole('link', { name: supplier }));
    const approval = within(
      await screen.findByRole('dialog', { name: supplier }),
    );
    await waitFor(() =>
      expect(approval.getByRole('button', { name: 'Approve' })).toBeEnabled(),
    );
    await visitor.click(approval.getByRole('button', { name: 'Approve' }));
    const history = within(
      approval.getByRole('region', { name: 'Audit history' }),
    );
    expect(await history.findByText('Approved', { exact: true })).toBeVisible();
    expect(history.getByText('Chain verified')).toBeVisible();
    expect(history.getAllByText(/demo-buyer/)).toHaveLength(2);
    expect(history.getByText(/demo-approver/)).toBeVisible();
    expect(transition.mock.lastCall?.[2].expected_version).toBe(2);
  });

  it('requires a rejection reason and shows who cannot approve their own order', async () => {
    setDemoRole('admin');
    const visitor = user();
    await openPlan();
    await visitor.click(screen.getByRole('button', { name: draftButton }));
    const { sheet } = await orderForApproval(visitor);
    await visitor.click(sheet.getByRole('button', { name: 'Submit' }));
    await sheet.findByText('Pending approval');
    const transition = vi.spyOn(api, 'transitionOrder');
    await visitor.click(sheet.getByRole('button', { name: 'Approve' }));
    expect(await sheet.findByText('Separation of duties')).toBeVisible();
    expect(
      sheet.getByText(
        'The person who drafted or submitted an order cannot approve it.',
      ),
    ).toBeVisible();
    await visitor.click(sheet.getByRole('button', { name: 'Reject' }));
    expect(
      sheet.getByText('Give a reason for rejecting the order.'),
    ).toBeVisible();
    expect(transition).toHaveBeenCalledTimes(1);
    await visitor.type(
      sheet.getByLabelText(/Decision note/),
      'The supplier terms changed.',
    );
    await visitor.click(sheet.getByRole('button', { name: 'Reject' }));
    await sheet.findByRole('heading', { name: 'Recorded decision note' });
    expect(sheet.getByText('The supplier terms changed.')).toBeVisible();
    expect(transition.mock.lastCall?.[2].note).toBe(
      'The supplier terms changed.',
    );
  });

  it('replays the idempotency key, checks versions, and auto-approves below the threshold', async () => {
    const plan = mockPlan({ budget: testBudget });
    const line = plan.lines[0]!;
    plan.lines = [{ ...line, quantity: 1, spend: line.unit_cost }];
    plans.set(plan.plan_id, plan);
    const original = await api.draftOrders(plan.plan_id, 'fixture-draft-key');
    expect(await api.draftOrders(plan.plan_id, 'fixture-draft-key')).toEqual(
      original,
    );
    const order = original.items[0]!;
    expect(order.requires_approval).toBe(false);
    await expect(
      api.transitionOrder(order.order_id, 'submit', {
        expected_version: order.version + 1,
      }),
    ).rejects.toMatchObject({
      status: 409,
      detail: 'expected_version is stale; reload the order and retry.',
    });
    expect(
      await api.transitionOrder(order.order_id, 'submit', {
        expected_version: order.version,
      }),
    ).toMatchObject({
      state: 'approved',
      decided_by: 'automatic (below approval threshold)',
    });
    await expect(api.orderAudit(order.order_id)).rejects.toMatchObject({
      status: 403,
    });
  });

  it('blocks new drafts and submitting existing drafts that contain expired quotes', async () => {
    const visitor = user();
    const plan = mockPlan({ budget: testBudget });
    plan.lines = plan.lines.map((line) => ({
      ...line,
      buy_by: '2026-11-09',
      ...quoteDeadline('2026-11-09', '2026-11-20'),
    }));
    plans.set(plan.plan_id, plan);
    const existing = await api.draftOrders(plan.plan_id, 'expired-drafts');
    const draft = existing.items.find((item) => item.requires_approval)!;
    await expect(
      api.transitionOrder(draft.order_id, 'submit', {
        expected_version: draft.version,
      }),
    ).rejects.toMatchObject({
      status: 409,
      detail: expect.stringContaining(
        'One or more offers expired before the as-of week',
      ) as string,
    });
    await open('/app/orders?plan=' + plan.plan_id);
    await screen.findByText(/selected plan contains expired quotes/i);
    expect(screen.getByRole('button', { name: draftButton })).toBeDisabled();
    const { sheet } = await orderForApproval(visitor);
    expect(sheet.getAllByText('Expired').length).toBeGreaterThan(0);
    expect(sheet.getByRole('button', { name: 'Submit' })).toBeDisabled();
    expect(sheet.getByText('Draft', { exact: true })).toBeVisible();
  });

  it('keeps read-only plans visible to an approver and avoids automatic plan writes', async () => {
    setDemoRole('approver');
    const plan = mockPlan({ budget: testBudget });
    plans.set(plan.plan_id, plan);
    const create = vi.spyOn(api, 'fastPlan');
    await open('/app/command-center?plan=' + plan.plan_id);
    await screen.findByRole('table', { name: 'Buy plan' });
    expect(
      screen.getByRole('button', { name: 'Run optimization' }),
    ).toBeDisabled();
    await screen.findByText(
      'Your role does not have permission to create plans or run analyses.',
    );
    expect(create).not.toHaveBeenCalled();
    await expect(api.fastPlan({ budget: testBudget })).rejects.toMatchObject({
      status: 403,
      detail: 'The approver role cannot create plans or run analyses.',
    });
  });
});
