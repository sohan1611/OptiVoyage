import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import type { PlanResponse } from '@/api/types';
import { renderWorkspace } from '@/test/render-workspace';
import { mockPlan, products } from '@/mocks/fixtures';
import { mockPricing, mockTiming } from '@/mocks/analysis-fixtures';
import { plans } from '@/mocks/optimizer-fixtures';
import { problem } from '@/mocks/handlers';
import { server } from '@/mocks/node';
import Pricing from './pricing';

vi.mock('@/components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} />
  ),
}));
function openPricing(
  cached: PlanResponse[] = [mockPlan({ budget: 50_000_000 })],
) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  cached.forEach((plan, index) => {
    plans.set(plan.plan_id, plan);
    cache.setQueryData(['plan', plan.plan_id], plan, { updatedAt: index + 1 });
  });
  return renderWorkspace('/app/pricing', Pricing, cache);
}

describe('Pricing & Timing', () => {
  it('selects the highest-spend line of the latest plan and sends both product and week when selectors change', async () => {
    const older = mockPlan({ budget: 25_000_000 });
    const latest = mockPlan({ budget: 50_000_000 });
    const target = latest.lines[5]!;
    target.spend = Math.max(...latest.lines.map((line) => line.spend)) + 40_000;
    const pricing = vi.spyOn(api, 'pricingCurve');
    const timing = vi.spyOn(api, 'timingAnalysis');
    openPricing([older, latest]);
    const product = await screen.findByRole('combobox', { name: 'Product' });
    expect(product).toHaveValue(target.product_id);
    expect(screen.getByRole('combobox', { name: 'Travel week' })).toHaveValue(
      target.travel_week,
    );
    await screen.findByRole('heading', { name: 'Price response' });
    expect(pricing).toHaveBeenCalledWith(
      target.product_id,
      target.travel_week,
      expect.any(AbortSignal),
    );
    expect(timing).toHaveBeenCalledWith(
      target.product_id,
      target.travel_week,
      expect.any(AbortSignal),
    );
    expect(
      screen.getByRole('table', { name: 'Markdown ladder' }),
    ).toBeInTheDocument();
    await userEvent.selectOptions(product, products[0]!.product_id);
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Travel week' }),
      '2027-01-04',
    );
    await waitFor(() =>
      expect(pricing).toHaveBeenLastCalledWith(
        products[0]!.product_id,
        '2027-01-04',
        expect.any(AbortSignal),
      ),
    );
    await waitFor(() =>
      expect(timing).toHaveBeenLastCalledWith(
        products[0]!.product_id,
        '2027-01-04',
        expect.any(AbortSignal),
      ),
    );
    await screen.findByRole('heading', { name: 'Buy now vs wait' });
  });
  it.each(['buy_now', 'wait'] as const)(
    'shows the %s recommendation badge from the response',
    async (recommendation) => {
      server.use(
        http.get('*/api/v1/timing/:product_id', ({ params, request }) =>
          HttpResponse.json({
            ...mockTiming(
              String(params.product_id),
              new URL(request.url).searchParams.get('travel_week')!,
            ),
            recommendation,
          }),
        ),
      );
      openPricing();
      expect(
        await screen.findByLabelText('Purchase recommendation'),
      ).toHaveTextContent(recommendation === 'buy_now' ? 'Buy now' : 'Wait');
      expect(screen.getByText('Order by')).toBeInTheDocument();
      expect(screen.getByText('Expected rate change')).toBeInTheDocument();
      expect(screen.getByText('Availability at purchase')).toBeInTheDocument();
    },
  );
  it('reports expiry, stale quotes and waiting costs without recommending purchase of an expired offer', async () => {
    server.use(
      http.get('*/api/v1/timing/:product_id', ({ params, request }) =>
        HttpResponse.json({
          ...mockTiming(
            String(params.product_id),
            new URL(request.url).searchParams.get('travel_week')!,
          ),
          recommendation: 'wait',
          offer_expires: '2026-11-09',
          weeks_until_expiry: -1,
          deadline_status: 'expired',
          order_deadline: '2026-11-15',
          expected_cost_of_waiting: 135214,
          quote_age_weeks: 3,
          stale_quote: true,
          offer_expiry_reason: 'This offer expired before the decision week.',
        }),
      ),
    );
    openPricing();
    expect(
      await screen.findByLabelText('Purchase recommendation'),
    ).toHaveTextContent('Offer expired');
    expect(
      screen.getByText('Purchase recommendation for this offer: Wait.'),
    ).toBeInTheDocument();
    expect(screen.getByText('15 Nov 2026')).toBeInTheDocument();
    expect(
      screen.getByText('This offer expired before the decision week.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Stale quote')).toBeInTheDocument();
    expect(screen.getByTitle('₹1,35,214')).toHaveTextContent('₹1.35 L');
    expect(screen.queryByText(/Recommended purchase:/)).not.toBeInTheDocument();
    expect(
      screen.queryByText('Buy now', { exact: true }),
    ).not.toBeInTheDocument();
    expect(
      await screen.findByText('Recommended price within guardrails'),
    ).toBeInTheDocument();
    expect(screen.getByText('Break-even price')).toBeInTheDocument();
  });
  it('retries independent pricing and timing failures', async () => {
    server.use(
      http.get(
        '*/api/v1/pricing/:product_id',
        () => problem(503, 'Unavailable', 'Pricing retry.'),
        { once: true },
      ),
      http.get(
        '*/api/v1/timing/:product_id',
        () => problem(503, 'Unavailable', 'Timing retry.'),
        { once: true },
      ),
    );
    openPricing();
    await screen.findByText('Pricing retry.');
    await screen.findByText('Timing retry.');
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry price response' }),
    );
    await screen.findByRole('heading', { name: 'Price response' });
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry purchase timing' }),
    );
    await screen.findByLabelText('Purchase recommendation');
  });
  it('handles empty catalog and avoids pricing requests', async () => {
    const pricing = vi.spyOn(api, 'pricingCurve');
    server.use(
      http.get('*/api/v1/catalog/products', () =>
        HttpResponse.json({ items: [], total: 0, limit: 500, offset: 0 }),
      ),
    );
    openPricing();
    await screen.findByRole('heading', {
      name: 'No products or travel weeks available',
    });
    expect(pricing).not.toHaveBeenCalled();
  });
  it('handles empty curves, markdowns and timing points', async () => {
    server.use(
      http.get('*/api/v1/pricing/:product_id', ({ params, request }) =>
        HttpResponse.json({
          ...mockPricing(
            String(params.product_id),
            new URL(request.url).searchParams.get('travel_week')!,
          ),
          points: [],
          markdown_ladder: [],
        }),
      ),
      http.get('*/api/v1/timing/:product_id', ({ params, request }) =>
        HttpResponse.json({
          ...mockTiming(
            String(params.product_id),
            new URL(request.url).searchParams.get('travel_week')!,
          ),
          points: [],
        }),
      ),
    );
    openPricing();
    await screen.findByText(
      'No price-response points available for this product and travel week. Choose a different product or week.',
    );
    expect(
      screen.getByText(
        'No markdown steps recommended. Review the price response before changing the current price.',
      ),
    ).toBeInTheDocument();
    await screen.findByText(
      'No purchase timing projections available. Choose a different product or travel week.',
    );
  });
  it('creates a fallback plan when no latest plan is cached', async () => {
    const create = vi.spyOn(api, 'fastPlan');
    openPricing([]);
    await screen.findByRole('heading', { name: 'Price response' });
    expect(create).toHaveBeenCalledTimes(1);
  });
});
