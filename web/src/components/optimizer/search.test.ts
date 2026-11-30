import { describe, expect, it } from 'vitest';
import { optimizerSearch } from './search';

describe('optimizer navigation controls', () => {
  it('accepts a raised risk setting and originating budget', () => {
    expect(optimizerSearch({ budget: 25000000, risk_aversion: 1.5 })).toEqual({
      budget: 25000000,
      risk_aversion: 1.5,
    });
  });
  it('keeps offer IDs intact, deduplicates them and preserves an empty shortlist', () => {
    expect(
      optimizerSearch({ include_offer_ids: ['a,b', 'offer+2', 'a,b'] }),
    ).toEqual({
      include_offer_ids: ['a,b', 'offer+2'],
    });
    expect(optimizerSearch({ include_offer_ids: [] })).toEqual({
      include_offer_ids: [],
    });
    expect(optimizerSearch({ include_offer_ids: ['valid', 3] })).toEqual({});
  });
  it.each([
    '',
    '?budget=-1&risk_aversion=-2',
    '?budget=Infinity&risk_aversion=NaN',
    '?budget=10000000001&risk_aversion=',
  ])('ignores invalid controls in %s', (search) => {
    expect(
      optimizerSearch(Object.fromEntries(new URLSearchParams(search))),
    ).toEqual({});
  });
});
