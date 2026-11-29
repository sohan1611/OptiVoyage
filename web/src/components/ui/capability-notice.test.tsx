import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { CapabilityNotice } from './capability-notice';

describe('CapabilityNotice', () => {
  it('shows the reason and alternative only when a feature is unavailable', () => {
    const { rerender } = render(
      <CapabilityNotice
        feature="Fresh backtests"
        capability={{ available: true, reason: null, alternative: null }}
      />,
    );
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
    rerender(
      <CapabilityNotice
        feature="Fresh backtests"
        capability={{
          available: false,
          reason: 'Disabled on free hosting.',
          alternative: 'Use the precomputed comparison.',
        }}
      />,
    );
    const note = screen.getByRole('note', {
      name: 'Fresh backtests unavailable',
    });
    expect(note).toHaveTextContent('Disabled on free hosting.');
    expect(note).toHaveTextContent('Instead: Use the precomputed comparison.');
  });
});
