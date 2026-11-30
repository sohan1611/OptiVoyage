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
