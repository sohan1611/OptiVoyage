import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { renderWorkspace } from '@/test/render-workspace';
import { opportunities } from '@/mocks/demand-fixtures';
import { server } from '@/mocks/node';
import { problem } from '@/mocks/handlers';
import { formatNumber, formatPct } from '@/lib/format';
import Opportunities from './opportunities';

function openOpportunities(mode = 'light') {
  window.localStorage.setItem('optivoyage-theme', mode);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return renderWorkspace('/app/opportunities', Opportunities, cache);
}
function rows() {
  return within(screen.getByRole('table', { name: 'Opportunities' }))
    .getAllByRole('row')
    .slice(1);
}
function serveItems(items: typeof opportunities) {
  server.use(
    http.get('*/api/v1/opportunities', () =>
      HttpResponse.json({ items, total: items.length, limit: 500, offset: 0 }),
    ),
  );
}
describe('Opportunities', () => {
  it.each(['light', 'dark'])(
    'renders score ranking and accurate summaries in %s mode',
    async (mode) => {
      openOpportunities(mode);
      await screen.findByRole('table', { name: 'Opportunities' });
      expect(document.documentElement.classList.contains('dark')).toBe(
        mode === 'dark',
      );
      expect(rows()).toHaveLength(60);
      expect(rows()[0]).toHaveAttribute(
        'data-item-id',
        opportunities[0]!.item_id,
      );
      const summary = screen.getByLabelText('Opportunity summary');
      expect(
        within(summary).getByRole('region', {
          name: 'Opportunities',
        }),
      ).toHaveTextContent('Page opportunities60');
    },
  );
  it('filters destination, kind and minimum score together, then resets', async () => {
    const user = userEvent.setup();
    openOpportunities();
    await screen.findByRole('table', { name: 'Opportunities' });
    await user.selectOptions(screen.getByLabelText('Destination'), 'goa');
    await waitFor(() =>
      expect(rows()).toHaveLength(
        opportunities.filter((item) => item.destination_id === 'goa').length,
      ),
    );
    await user.click(screen.getByRole('radio', { name: 'Hotels' }));
    await waitFor(() =>
      expect(rows()).toHaveLength(
        opportunities.filter(
          (item) => item.destination_id === 'goa' && item.kind === 'hotel_room',
        ).length,
      ),
    );
    const slider = screen.getByRole('slider', { name: 'Minimum score' });
    slider.focus();
    await user.keyboard('{End}{ArrowLeft>10/}');
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveAttribute(
      'data-item-id',
      opportunities[0]!.item_id,
    );
    expect(slider).toHaveAttribute('aria-valuenow', '0.9');
    await user.click(screen.getByRole('button', { name: 'Reset filters' }));
    await waitFor(() => expect(rows()).toHaveLength(60));
    expect(slider).toHaveAttribute('aria-valuenow', '0');
    expect(screen.getByLabelText('Destination')).toHaveValue('');
    expect(screen.getByRole('radio', { name: 'All kinds' })).toHaveAttribute(
      'aria-checked',
      'true',
    );
    await user.click(screen.getByRole('radio', { name: 'Flights' }));
    await waitFor(() =>
      expect(rows()).toHaveLength(
        opportunities.filter((item) => item.kind === 'flight_block').length,
      ),
    );
  });
  it('sorts discount numerically, updates the summary and opens the sheet on row click', async () => {
    const items = opportunities.slice(0, 3).map((item, index) => ({
      ...item,
      rate_discount: [0.1, 0.4, 0.25][index]!,
      score: [0.95, 0.7, 0.85][index]!,
    }));
    serveItems(items);
    const user = userEvent.setup();
    openOpportunities();
    await screen.findByRole('table', { name: 'Opportunities' });
    const summary = screen.getByLabelText('Opportunity summary');
    expect(summary).toHaveTextContent('Page opportunities3');
    expect(
      within(summary).getByRole('region', { name: 'Average score' }),
    ).toHaveTextContent('0.83');
    expect(
      within(summary).getByRole('region', { name: 'Average discount' }),
    ).toHaveTextContent(formatPct(0.25));
    expect(summary).toHaveTextContent(
      'Total P50 demand' +
        formatNumber(items.reduce((sum, item) => sum + item.demand_p50, 0)),
    );
    expect(summary).toHaveTextContent('Median discount' + formatPct(0.25));
    await user.click(screen.getByRole('button', { name: 'Discount (%)' }));
    expect(rows().map((row) => row.getAttribute('data-item-id'))).toEqual([
      items[1]!.item_id,
      items[2]!.item_id,
      items[0]!.item_id,
    ]);
    expect(
      screen.getByRole('columnheader', { name: /Discount/ }),
    ).toHaveAttribute('aria-sort', 'descending');
    await user.click(screen.getByRole('button', { name: 'Discount (%)' }));
    expect(rows().map((row) => row.getAttribute('data-item-id'))).toEqual([
      items[0]!.item_id,
      items[2]!.item_id,
      items[1]!.item_id,
    ]);
    await user.selectOptions(
      screen.getByRole('combobox', { name: 'Sort' }),
      'Largest discount first',
    );
    expect(rows()[0]).toHaveAttribute('data-item-id', items[1]!.item_id);
    await user.click(screen.getByRole('button', { name: 'Discount (%)' }));
    await user.click(rows()[0]!);
    const sheet = screen.getByRole('dialog', { name: items[0]!.product_name });
    expect(sheet).toHaveTextContent(items[0]!.reasons[0]!.label);
    expect(sheet).toHaveTextContent('Demand gap');
    expect(
      within(sheet).getByRole('heading', { name: 'Score breakdown' }),
    ).toBeVisible();
    expect(sheet).toHaveTextContent('Multiply these three terms');
    expect(sheet).toHaveTextContent('Demand P10–P90');
    expect(sheet).toHaveTextContent(items[0]!.supplier_name!);
    expect(
      await within(sheet).findByText('29 Nov 2026', { selector: 'time' }),
    ).toBeVisible();
    expect(within(sheet).getByText('Upcoming', { exact: true })).toBeVisible();
    expect(sheet).toHaveTextContent(formatNumber(items[0]!.available_units));
    const add = within(sheet).getByRole('button', { name: 'Add to shortlist' });
    await user.click(add);
    expect(
      within(sheet).getByRole('button', { name: 'Remove from shortlist' }),
    ).toBeEnabled();
  });
  it('displays unknown opportunity fields and disables selection without an offer', async () => {
    const item = opportunities.find((entry) => entry.offer_id === null)!;
    serveItems([item]);
    openOpportunities();
    await screen.findByRole('table', { name: 'Opportunities' });
    expect(within(rows()[0]!).getByRole('checkbox')).toBeDisabled();
    await userEvent.click(within(rows()[0]!).getByRole('button'));
    const sheet = within(screen.getByRole('dialog'));
    expect(sheet.getAllByText('Unknown')).toHaveLength(2);
    expect(sheet.getByText('Unavailable')).toBeVisible();
    expect(
      sheet.getByRole('button', { name: 'Add to shortlist' }),
    ).toBeDisabled();
  });
  it('opens details from the keyboard and returns focus when closed', async () => {
    openOpportunities();
    await screen.findByRole('table', { name: 'Opportunities' });
    const button = within(rows()[0]!).getByRole('button');
    button.focus();
    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(button).toHaveFocus();
  });
  it('shows skeletons, retries errors and handles empty filters', async () => {
    let failRequest!: () => void;
    const response = new Promise<void>((resolve) => {
      failRequest = resolve;
    });
    server.use(
      http.get(
        '*/api/v1/opportunities',
        async () => {
          await response;
          return problem(503, 'Unavailable', 'Opportunities retry.');
        },
        { once: true },
      ),
    );
    openOpportunities();
    expect(
      await screen.findByRole('status', { name: 'Loading opportunities' }),
    ).toBeInTheDocument();
    failRequest();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Opportunities retry.',
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry opportunities' }),
    );
    await screen.findByRole('table', { name: 'Opportunities' });
    screen.getByRole('slider', { name: 'Minimum score' }).focus();
    await userEvent.keyboard('{End}');
    expect(
      screen.getByRole('heading', { name: 'No opportunities match' }),
    ).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'Clear filters' }),
    );
    expect(rows()).toHaveLength(60);
  });
  it('handles an empty response and absent median discount', async () => {
    serveItems([]);
    openOpportunities();
    expect(
      await screen.findByRole('heading', { name: 'No opportunities match' }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole('region', { name: 'Average score' })).getByText(
        '—',
      ),
    ).toBeInTheDocument();
  });
  it('pages through large results and resets the page when kind changes', async () => {
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(620);
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1000);
    vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(
      37000,
    );
    const candidates = Array.from({ length: 501 }, (_, index) => ({
      ...opportunities[index % opportunities.length]!,
      item_id: 'candidate-' + index,
      score: 1 - index / 1000,
    }));
    const requests: URL[] = [];
    server.use(
      http.get('*/api/v1/opportunities', ({ request }) => {
        const url = new URL(request.url);
        requests.push(url);
        const offset = Number(url.searchParams.get('offset') ?? 0);
        const kind = url.searchParams.get('kind');
        const filtered = candidates.filter(
          (item) => !kind || item.kind === kind,
        );
        return HttpResponse.json({
          items: filtered.slice(offset, offset + 500),
          total: filtered.length,
          limit: 500,
          offset,
        });
      }),
    );
    const user = userEvent.setup();
    openOpportunities();
    await screen.findByRole('navigation', { name: 'Opportunity pages' });
    expect(
      screen.getByRole('button', { name: 'Previous page' }),
    ).toBeDisabled();
    expect(
      screen.getByText(
        /Summary, minimum score and sorting apply to the current page/,
      ),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Next page' }));
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveAttribute('data-item-id', 'candidate-500');
    expect(within(rows()[0]!).getAllByRole('cell')[1]).toHaveTextContent('501');
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Previous page' }));
    await waitFor(() =>
      expect(
        screen.getByRole('table', { name: 'Opportunities' }),
      ).toHaveAttribute('aria-rowcount', '501'),
    );
    await user.click(screen.getByRole('button', { name: 'Next page' }));
    await waitFor(() => expect(rows()).toHaveLength(1));
    await user.click(screen.getByRole('radio', { name: 'Flights' }));
    await waitFor(() =>
      expect(requests.at(-1)?.searchParams.get('kind')).toBe('flight_block'),
    );
    expect(requests.at(-1)?.searchParams.get('offset')).toBe('0');
    await waitFor(() =>
      expect(
        screen.queryByRole('navigation', { name: 'Opportunity pages' }),
      ).not.toBeInTheDocument(),
    );
  });
  it('virtualizes more than 100 rows and keeps all rows in the accessible count', async () => {
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(620);
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1000);
    vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(
      12000,
    );
    serveItems(
      Array.from({ length: 160 }, (_, index) => ({
        ...opportunities[index % opportunities.length]!,
        item_id: 'virtual-' + index,
        score: 1 - index / 200,
      })),
    );
    openOpportunities();
    const table = await screen.findByRole('table', { name: 'Opportunities' });
    expect(table).toHaveAttribute('aria-rowcount', '161');
    await waitFor(() => expect(rows().length).toBeGreaterThan(0));
    expect(rows().length).toBeLessThan(160);
    const region = screen.getByRole('region', { name: 'Opportunity rows' });
    fireEvent.scroll(region, { target: { scrollTop: 5000 } });
    await waitFor(() =>
      expect(rows()[0]).not.toHaveAttribute('data-item-id', 'virtual-0'),
    );
  });
});
