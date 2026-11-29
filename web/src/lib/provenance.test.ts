import { describe, expect, it } from 'vitest';
import { freeMeta, meta } from '@/mocks/fixtures';
import { datasetDescription, simulationLabel } from './provenance';

describe('dataset labels', () => {
  it('never labels imported data as simulated or simulated data as imported', () => {
    expect(simulationLabel(meta)).toMatch(/^Simulated data · small · as of/);
    const imported = {
      ...meta,
      dataset: {
        ...meta.dataset,
        simulated: false,
        source: 'Supplier CSV import',
      },
    };
    expect(simulationLabel(imported)).toMatch(
      /^Imported data · Supplier CSV import · as of/,
    );
    expect(datasetDescription(imported)).toMatch(/^Imported dataset/);
    expect(datasetDescription(freeMeta)).toMatch(/^Synthetic market twin/);
  });
});
