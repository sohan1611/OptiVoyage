import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { PageMetadata } from './page-metadata';

describe('page metadata', () => {
  it('updates the document title and reuses the existing description across pages', () => {
    document.title = 'Initial title';
    const meta = document.createElement('meta');
    meta.name = 'description';
    meta.content = 'Initial description';
    document.head.append(meta);
    const view = render(
      <PageMetadata title="Command Center" description="Plan inventory." />,
    );
    expect(document.title).toBe('Command Center \u00b7 OptiVoyage');
    expect(
      document.head.querySelectorAll('meta[name="description"]'),
    ).toHaveLength(1);
    expect(meta.content).toBe('Plan inventory.');
    view.rerender(
      <PageMetadata
        title="Optimizer Studio"
        description="Explore allocation."
      />,
    );
    expect(document.title).toBe('Optimizer Studio \u00b7 OptiVoyage');
    expect(meta.content).toBe('Explore allocation.');
    view.unmount();
    expect(meta.content).toBe('Initial description');
    meta.remove();
  });
});
