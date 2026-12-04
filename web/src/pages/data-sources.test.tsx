import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router';
import { http, HttpResponse } from 'msw';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { setDemoRole } from '@/api/identity';
import { createAppRouter } from '@/app/router';
import { Providers } from '@/app/providers';
import { importSchema } from '@/mocks/import-fixtures';
import { server } from '@/mocks/node';

// jsdom's FormData and File cannot be streamed by Node's fetch, which MSW intercepts.
// Browsers are unaffected; here uploads use Node's own implementations.
const jsdomGlobals = { FormData: globalThis.FormData, File: globalThis.File };
beforeAll(async () => {
  // Node's fetch parses forms with its own FormData; File comes from Node's buffer module
  // (a non-literal specifier keeps Node types out of the browser build's type check).
  const form = await new Response('a=1', {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  }).formData();
  const buffer = 'node:buffer';
  const { File: NodeFile } = (await import(/* @vite-ignore */ buffer)) as {
    File: typeof File;
  };
  Object.assign(globalThis, { FormData: form.constructor, File: NodeFile });
});
afterAll(() => {
  Object.assign(globalThis, jsdomGlobals);
});

const sample = {
  text: 'x',
  integer: '1',
  number: '1.5',
  date: '2026-01-05',
  boolean: 'true',
};

/** One CSV per required table with canonical headers; bookings uses "Units" and a chosen value. */
function requiredFiles(units = '3', skip: string[] = []) {
  return importSchema.tables
    .filter((table) => table.required && !skip.includes(table.name))
    .map((table) => {
      const header = table.columns.map((column) =>
        table.name === 'bookings' && column.name === 'units'
          ? 'Units'
          : column.name,
      );
      const row = (value: string) =>
        table.columns
          .map((column) =>
            table.name === 'bookings' && column.name === 'units'
              ? value
              : sample[column.type],
          )
          .join(',');
      const rows =
        table.name === 'bookings'
          ? [row('2'), row(units), row('4')]
          : [row('1')];
      return new File(
        [[header.join(','), ...rows].join('\n')],
        `${table.name}.csv`,
        {
          type: 'text/csv',
        },
      );
    });
}

async function openDataSources() {
  const router = createAppRouter(
    createMemoryHistory({ initialEntries: ['/app/data-sources'] }),
  );
  await router.load();
  render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  );
  await screen.findByRole('heading', { level: 1, name: 'Data sources' });
}

async function uploadAndRead(files: File[]) {
  await userEvent.upload(await screen.findByLabelText('Choose files'), files);
  await userEvent.click(screen.getByRole('button', { name: 'Read files' }));
  return screen.findByRole('table', { name: 'Uploaded files' });
}

describe('Data sources', () => {
  it('maps uploaded files, checks every row and publishes a named dataset', async () => {
    setDemoRole('admin');
    await openDataSources();
    expect(
      await screen.findByText(/No imported datasets on this server yet/),
    ).toBeVisible();
    const uploaded = await uploadAndRead(requiredFiles());
    expect(
      within(uploaded).getByLabelText('Table for bookings.csv'),
    ).toHaveValue('bookings');
    expect(
      screen.getByRole('combobox', { name: 'Source for Bookings units' }),
    ).toHaveValue('Units');
    const publish = screen.getByRole('button', { name: 'Publish dataset' });
    expect(publish).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: 'Check files' }));
    const results = await screen.findByRole('region', {
      name: /Check \(dry run\)/,
    });
    expect(await within(results).findByText('Ready to publish')).toBeVisible();
    const stored = within(results).getByRole('table', {
      name: 'Rows to store',
    });
    expect(
      within(stored).getByRole('row', { name: /FX rates/ }),
    ).toHaveTextContent('Not supplied (stored empty)');
    expect(
      within(stored).getByRole('row', { name: /Bookings/ }),
    ).toHaveTextContent('3');
    await userEvent.type(screen.getByLabelText('Dataset name'), 'Agency-Q4');
    expect(screen.getByLabelText('Dataset name')).toHaveValue('agency-q4');
    await userEvent.click(publish);
    expect(await screen.findByText(/Published/)).toHaveTextContent(
      'Published agency-q4 (3 bookings rows). Set OPTIVOYAGE_DATASET=agency-q4 and restart the API to plan on it.',
    );
    const library = await screen.findByRole('table', {
      name: 'Published imports',
    });
    expect(
      within(library).getByRole('cell', { name: 'agency-q4' }),
    ).toBeVisible();
  });

  it('shows row-level errors and requires a fresh check before publishing', async () => {
    await openDataSources();
    await uploadAndRead(requiredFiles('many'));
    await userEvent.click(screen.getByRole('button', { name: 'Check files' }));
    expect(
      await screen.findByText('Fix errors before publishing'),
    ).toBeVisible();
    const issues = screen.getByRole('table', { name: 'Import issues' });
    const error = within(issues).getByRole('row', {
      name: /units: 1 invalid int64 values/,
    });
    expect(within(error).getAllByRole('cell').at(-1)).toHaveTextContent('2');
    await userEvent.type(screen.getByLabelText('Dataset name'), 'agency');
    expect(
      screen.getByRole('button', { name: 'Publish dataset' }),
    ).toBeDisabled();
    const priceSource = screen.getByRole('combobox', {
      name: 'Source for Bookings avg_price',
    });
    await userEvent.selectOptions(priceSource, 'Units');
    expect(
      screen.getByText(
        'Bookings: “Units” is mapped to both units and avg_price.',
      ),
    ).toBeVisible();
    expect(screen.getByRole('button', { name: 'Check files' })).toBeDisabled();
    expect(
      screen.getByRole('button', { name: 'Publish dataset' }),
    ).toBeDisabled();
    await userEvent.selectOptions(priceSource, 'Same value for every row…');
    expect(screen.getByText(/mapping changed after this check/)).toBeVisible();
    expect(
      screen.getByText('Bookings: enter a constant for avg_price.'),
    ).toBeVisible();
    expect(screen.getByRole('button', { name: 'Check files' })).toBeDisabled();
  });

  it('lists missing required tables and explains when publishing is unavailable', async () => {
    server.use(
      http.get('*/api/v1/imports/schema', () =>
        HttpResponse.json({
          ...importSchema,
          publish: {
            available: false,
            reason:
              'This hosted demo validates imports but does not store datasets.',
            alternative:
              'Run the API locally with the normal profile to publish an import.',
          },
        }),
      ),
    );
    await openDataSources();
    await uploadAndRead(requiredFiles('3', ['rate_quotes']));
    expect(
      screen.getByText('Assign a file to Rate quotes (required).'),
    ).toBeVisible();
    expect(screen.getByRole('button', { name: 'Check files' })).toBeDisabled();
    expect(
      screen.getByRole('note', { name: 'Publishing imports unavailable' }),
    ).toHaveTextContent('does not store datasets');
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: 'Publish dataset' }),
      ).toBeDisabled(),
    );
  });
});
