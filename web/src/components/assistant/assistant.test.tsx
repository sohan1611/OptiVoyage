import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import type { AssistantResponse } from '@/api/types';
import { createAppRouter } from '@/app/router';
import { Providers } from '@/app/providers';
import { assistantHandler } from '@/mocks/assistant-handler';
import { freeMeta, mockPlan } from '@/mocks/fixtures';
import { server } from '@/mocks/node';
import { createSimulation } from '@/mocks/operations-fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import { saveConversation, type ConversationMessage } from './conversation';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));

async function workspace(path: string) {
  const router = createAppRouter(
    createMemoryHistory({ initialEntries: [path] }),
  );
  await router.load();
  const view = render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { ...view, router };
}

async function openPanel() {
  await userEvent.click(
    await screen.findByRole('button', { name: 'Ask OptiVoyage' }),
  );
  return within(await screen.findByRole('dialog', { name: 'Assistant' }));
}

async function compose(text: string) {
  const input = screen.getByRole('textbox', { name: 'Message' });
  await waitFor(() => expect(input).toBeEnabled());
  await userEvent.type(input, text);
  return input;
}

function savedPlan() {
  const plan = mockPlan({ budget: 25_000_000 });
  plans.set(plan.plan_id, plan);
  return plan;
}

const evidence: AssistantResponse = {
  reply: 'The **allocation** uses the selected plan.',
  tools_used: [{ name: 'get_plan', summary: 'Looked up the selected plan' }],
  references: [
    { kind: 'page', id: 'proof', label: 'Open Proof', path: '/app/proof' },
    {
      kind: 'page',
      id: 'external',
      label: 'Outside reference',
      path: '//outside.invalid/app/proof',
    },
    {
      kind: 'page',
      id: 'unsafe',
      label: 'Invalid reference',
      path: 'javascript:alert(1)',
    },
  ],
  endpoint_slot: 1,
  as_of: '2026-11-20',
  simulated: true,
};
const endpoint = '*/api/v1/assistant/chat';

describe('Assistant', () => {
  it('opens by shortcut, traps focus and returns focus to its top bar button', async () => {
    await workspace('/app/settings');
    const trigger = await screen.findByRole('button', {
      name: 'Ask OptiVoyage',
    });
    expect(trigger).toHaveAttribute('aria-keyshortcuts', 'Control+/ Meta+/');
    await userEvent.hover(trigger);
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Ctrl+/');
    await userEvent.keyboard('{Control>}/{/Control}');
    const panel = await screen.findByRole('dialog', { name: 'Assistant' });
    const input = within(panel).getByRole('textbox', { name: 'Message' });
    await waitFor(() => expect(input).toHaveFocus());
    for (let index = 0; index < 8; index++) {
      await userEvent.tab();
      expect(panel).toContainElement(document.activeElement as HTMLElement);
    }
    await userEvent.keyboard('{Escape}');
    await waitFor(() =>
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument(),
    );
    expect(trigger).toHaveFocus();
  });

  it('uses the Pricing inventory in view and lets the buyer clear all request context', async () => {
    const plan = savedPlan();
    const line = plan.lines[0]!;
    const requests = vi.spyOn(api, 'assistantChat');
    await workspace(
      `/app/pricing?plan=${plan.plan_id}&product=${line.product_id}&week=${line.travel_week}`,
    );
    await screen.findByRole('combobox', { name: 'Product' });
    const panel = await openPanel();
    const context = panel.getByText(/^Answering about:/);
    expect(context).toHaveTextContent(`plan ${plan.plan_id}, Pricing & Timing`);
    expect(context).toHaveTextContent(line.product_name);
    expect(
      panel.getByRole('button', { name: /Should I buy now/ }),
    ).toBeEnabled();
    const input = await compose('Check timing');
    await userEvent.keyboard('{Shift>}{Enter}{/Shift}');
    await userEvent.type(input, 'for this week');
    expect(input).toHaveValue('Check timing\nfor this week');
    expect(input).toHaveAttribute('maxLength', '2000');
    expect(panel.getByText('26 / 2,000 characters')).toBeVisible();
    await userEvent.keyboard('{Enter}');
    await panel.findByRole('link', { name: 'Pricing and timing' });
    expect(requests.mock.calls[0]?.[0]).toEqual({
      context: {
        plan_id: plan.plan_id,
        page: 'pricing',
        session_id: null,
        product_id: line.product_id,
        travel_week: line.travel_week,
      },
      messages: [{ role: 'user', content: 'Check timing\nfor this week' }],
    });
    await userEvent.click(panel.getByRole('button', { name: 'Clear context' }));
    expect(panel.getByText('Page context cleared')).toBeVisible();
    await compose('What information is available?');
    await userEvent.click(panel.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(requests).toHaveBeenCalledTimes(2));
    expect(requests.mock.calls[1]?.[0]).not.toHaveProperty('context');
  });

  it('includes the selected Live Ops session and pickup inventory', async () => {
    const plan = savedPlan();
    const session = createSimulation(plan);
    const requests = vi.spyOn(api, 'assistantChat');
    await workspace(
      `/app/live-ops?plan=${plan.plan_id}&session=${session.session_id}`,
    );
    await screen.findByRole('combobox', { name: 'Inventory item' });
    const panel = await openPanel();
    expect(panel.getByText(/^Answering about:/)).toHaveTextContent(
      session.session_id,
    );
    await userEvent.click(
      panel.getByRole('button', {
        name: 'Which open alerts need attention first?',
      }),
    );
    await panel.findByRole('link', { name: 'Live Ops alert inbox' });
    expect(requests.mock.calls[0]?.[0].context).toEqual({
      page: 'live-ops',
      session_id: session.session_id,
      plan_id: plan.plan_id,
      product_id: plan.lines[0]!.product_id,
      travel_week: plan.lines[0]!.travel_week,
    });
  });

  it('shows typing, renders reply evidence, navigates in place, restores the conversation, and clears it', async () => {
    const plan = savedPlan();
    let respond!: () => void;
    const pending = new Promise<void>((resolve) => {
      respond = resolve;
    });
    server.use(
      http.post(
        endpoint,
        async () => {
          await pending;
          return HttpResponse.json(evidence);
        },
        { once: true },
      ),
    );
    const view = await workspace(`/app/command-center?plan=${plan.plan_id}`);
    const panel = await openPanel();
    const starter = await panel.findByRole('button', {
      name: 'Why did this plan pick these destinations?',
    });
    await userEvent.click(starter);
    expect(await panel.findByText('Assistant is typing…')).toBeVisible();
    respond();
    const link = await panel.findByRole('link', { name: 'Open Proof' });
    expect(panel.getByRole('list', { name: 'Conversation' })).toHaveAttribute(
      'aria-live',
      'polite',
    );
    expect(panel.getByText('allocation').tagName).toBe('STRONG');
    expect(panel.getByText('Looked up the selected plan')).toBeVisible();
    expect(
      panel.queryByRole('link', { name: 'Outside reference' }),
    ).not.toBeInTheDocument();
    expect(
      panel.queryByRole('link', { name: 'Invalid reference' }),
    ).not.toBeInTheDocument();
    await userEvent.click(link);
    await waitFor(() =>
      expect(view.router.state.location.pathname).toBe('/app/proof'),
    );
    expect(screen.getByRole('dialog', { name: 'Assistant' })).toBeVisible();
    expect(panel.getByText(/^Answering about:/)).toHaveTextContent('Proof');
    view.unmount();

    await workspace('/app/proof');
    const restored = await openPanel();
    expect(restored.getByText('Looked up the selected plan')).toBeVisible();
    expect(
      restored.getByText('Why did this plan pick these destinations?'),
    ).toBeVisible();
    await userEvent.click(
      restored.getByRole('button', { name: 'New conversation' }),
    );
    expect(
      restored.queryByText('Looked up the selected plan'),
    ).not.toBeInTheDocument();
    expect(
      restored.getByRole('list', { name: 'Conversation' }),
    ).toBeEmptyDOMElement();
    expect(
      await restored.findByRole('button', {
        name: /How does OptiVoyage compare/,
      }),
    ).toBeEnabled();
  });

  it('cancels the pending reply when starting a new conversation', async () => {
    let respond!: () => void;
    const pending = new Promise<void>((resolve) => {
      respond = resolve;
    });
    server.use(
      http.post(
        endpoint,
        async () => {
          await pending;
          return HttpResponse.json(evidence);
        },
        { once: true },
      ),
    );
    const requests = vi.spyOn(api, 'assistantChat');
    await workspace('/app/proof');
    const panel = await openPanel();
    await userEvent.click(
      await panel.findByRole('button', { name: /How does OptiVoyage compare/ }),
    );
    expect(await panel.findByText('Assistant is typing…')).toBeVisible();
    await userEvent.click(
      panel.getByRole('button', { name: 'New conversation' }),
    );
    expect(requests.mock.calls[0]?.[1]?.aborted).toBe(true);
    respond();
    expect(
      panel.getByRole('list', { name: 'Conversation' }),
    ).toBeEmptyDOMElement();
    expect(panel.queryByText('Assistant is typing…')).not.toBeInTheDocument();
  });

  it('sends at most ten messages from the restored transcript', async () => {
    const messages: ConversationMessage[] = Array.from(
      { length: 12 },
      (_, index) =>
        index % 2
          ? {
              role: 'assistant',
              content: 'Reply ' + index,
              tools_used: [],
              references: [],
            }
          : { role: 'user', content: 'Question ' + index },
    );
    saveConversation({ shareContext: false, messages });
    const requests = vi.spyOn(api, 'assistantChat');
    await workspace('/app/proof');
    const panel = await openPanel();
    expect(panel.getByText('Question 0')).toBeVisible();
    expect(panel.getByText('Page context cleared')).toBeVisible();
    await compose('Latest question');
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(requests).toHaveBeenCalled());
    expect(requests.mock.calls[0]?.[0]).toEqual({
      messages: [
        ...messages.slice(-9).map(({ role, content }) => ({ role, content })),
        { role: 'user', content: 'Latest question' },
      ],
    });
  });

  it('disables chat and shows the server reason and alternative on an unconfigured free profile', async () => {
    server.use(http.get('*/api/v1/meta', () => HttpResponse.json(freeMeta)));
    const run = vi.spyOn(api, 'assistantChat');
    await workspace('/app/settings');
    const panel = await openPanel();
    const notice = await panel.findByRole('note', {
      name: 'Assistant unavailable',
    });
    expect(notice).toHaveTextContent(
      'The Assistant is not configured on this demo server.',
    );
    expect(notice).toHaveTextContent(
      'Review the figures on the planning and analysis pages.',
    );
    const input = panel.getByRole('textbox', { name: 'Message' });
    expect(input).toBeDisabled();
    expect(panel.getByRole('button', { name: 'Send' })).toBeDisabled();
    expect(
      panel.queryByRole('heading', { name: 'Suggested questions' }),
    ).not.toBeInTheDocument();
    await userEvent.type(input, 'Why?{Enter}');
    expect(run).not.toHaveBeenCalled();
  });

  it('reports the 429 limit and retry time and prevents an immediate resend', async () => {
    server.use(assistantHandler('limited'));
    await workspace('/app/proof');
    const panel = await openPanel();
    await compose('Compare the benchmark');
    await userEvent.keyboard('{Enter}');
    const error = await panel.findByRole('alert');
    expect(error).toHaveTextContent(
      'Assistant rate limit exceeded: client per minute.',
    );
    expect(error).toHaveTextContent(/Retry at .+ \(local time\)/);
    expect(error.querySelector('time')).toHaveAttribute('datetime');
    expect(panel.getByRole('button', { name: 'Retry reply' })).toBeDisabled();
  });

  it('estimates the documented UTC reset when the browser cannot read Retry-After', async () => {
    server.use(
      http.post(endpoint, () =>
        HttpResponse.json(
          {
            type: 'about:blank',
            status: 429,
            title: 'Too Many Requests',
            detail: 'Assistant rate limit exceeded: server per day.',
          },
          { status: 429 },
        ),
      ),
    );
    await workspace('/app/proof');
    const panel = await openPanel();
    await compose('Compare the benchmark');
    await userEvent.keyboard('{Enter}');
    const error = await panel.findByRole('alert');
    expect(error).toHaveTextContent(
      'Assistant rate limit exceeded: server per day.',
    );
    expect(error).toHaveTextContent('Estimated retry time');
    expect(error.querySelector('time')?.getAttribute('datetime')).toMatch(
      /T00:00:00\.000Z$/,
    );
  });

  it.each([
    ['busy', 'The Assistant is busy. Try again shortly.'],
    ['unconfigured', 'The Assistant is not configured on this server.'],
  ] as const)(
    'reports the 503 %s detail without losing the question',
    async (mode, detail) => {
      server.use(assistantHandler(mode));
      await workspace('/app/proof');
      const panel = await openPanel();
      await compose('Compare the benchmark');
      await userEvent.keyboard('{Enter}');
      expect(await panel.findByRole('alert')).toHaveTextContent(detail);
      server.resetHandlers();
      await userEvent.click(panel.getByRole('button', { name: 'Retry reply' }));
      await panel.findByRole('link', { name: 'Backtest proof' });
      expect(panel.getAllByText('Compare the benchmark')).toHaveLength(1);
    },
  );

  it('uses request recovery for a network error and retries without duplicating the question', async () => {
    server.use(http.post(endpoint, () => HttpResponse.error(), { once: true }));
    await workspace('/app/proof');
    const panel = await openPanel();
    await compose('Compare the benchmark');
    await userEvent.keyboard('{Enter}');
    expect(await panel.findByRole('alert')).toHaveTextContent(
      'Unable to get an Assistant reply',
    );
    await userEvent.click(panel.getByRole('button', { name: 'Retry reply' }));
    await panel.findByRole('link', { name: 'Backtest proof' });
    expect(panel.getAllByText('Compare the benchmark')).toHaveLength(1);
  });
});
