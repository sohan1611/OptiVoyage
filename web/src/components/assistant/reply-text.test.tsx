import { render, screen, within } from '@testing-library/react';
import { expect, it } from 'vitest';
import { ReplyText } from './reply-text';

it('renders paragraphs, bullets and bold without interpreting markup or creating links', () => {
  const script = '<script>window.test = true</script>';
  const html = '<img src=x onerror=alert(1)>';
  const link = '[Click](javascript:alert(1))';
  const { container } = render(
    <ReplyText
      text={[
        '**Check the plan.**',
        '',
        '- ' + script,
        '* ' + html,
        '',
        link,
      ].join('\n')}
    />,
  );
  const list = within(screen.getByRole('list'));
  expect(list.getAllByRole('listitem')).toHaveLength(2);
  expect(list.getByText(script)).toBeVisible();
  expect(list.getByText(html)).toBeVisible();
  expect(screen.getByText(link)).toBeVisible();
  expect(screen.getByText('Check the plan.').tagName).toBe('STRONG');
  expect(container.querySelectorAll('script, img, a')).toHaveLength(0);
  expect(container.querySelectorAll('p')).toHaveLength(2);
});

it('renders a pipe table with its header, alignment and inline formatting', () => {
  const { container } = render(
    <ReplyText
      text={[
        'Top opportunities from `find_opportunities`:',
        '',
        '| Rank | Product | Score |',
        '|:-----|---------|------:|',
        '| 1 | **Goa beach** resort | 0.91 |',
        '| 2 | Dubai city hotel | 0.84 |',
        'Open Opportunities to act.',
      ].join('\n')}
    />,
  );
  const table = screen.getByRole('table');
  const headers = within(table).getAllByRole('columnheader');
  expect(headers.map((cell) => cell.textContent)).toEqual([
    'Rank',
    'Product',
    'Score',
  ]);
  const rows = within(table).getAllByRole('row');
  expect(rows).toHaveLength(3);
  expect(within(rows[1]!).getByText('Goa beach').tagName).toBe('STRONG');
  expect(within(rows[2]!).getAllByRole('cell')[2]).toHaveStyle({
    textAlign: 'right',
  });
  expect(screen.getByText('find_opportunities').tagName).toBe('CODE');
  expect(container.textContent).not.toContain('|');
  expect(container.textContent).not.toContain('---');
  expect(screen.getByText('Open Opportunities to act.').tagName).toBe('P');
});

it('keeps pipe text without a separator row as a paragraph', () => {
  render(<ReplyText text={'| not | a table |\n| still | text |'} />);
  expect(screen.queryByRole('table')).toBeNull();
  expect(screen.getByText(/not \| a table/)).toBeVisible();
});
