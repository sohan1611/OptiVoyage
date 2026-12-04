import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { ModelInfo } from '@/api/types';
import { ModelProvenance } from './model-provenance';

const model: ModelInfo = {
  name: 'quantile_forecast',
  version: '123456789abcdef',
  training_data_end: '2026-11-16',
  forecast_origin: '2026-11-16',
  dataset_revision: 'd91f00',
  trained_at: '2026-12-01T10:00:00Z',
};

describe('Model provenance', () => {
  it('treats the artifact date separately and exposes the revision', () => {
    render(<ModelProvenance model={model} asOf="2026-11-20" />);
    expect(screen.getByText('Artifact built')).toBeVisible();
    expect(screen.getByText('01 Dec 2026')).toBeVisible();
    expect(screen.getByText('Training data through')).toBeVisible();
    expect(screen.getByText('Forecast from week of')).toBeVisible();
    expect(screen.getByText('d91f00')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows a warning when training data extend beyond the decision date', () => {
    render(
      <ModelProvenance
        model={{ ...model, training_data_end: '2026-11-21' }}
        asOf="2026-11-20"
      />,
    );
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Model data extends past the decision date',
    );
  });
});
