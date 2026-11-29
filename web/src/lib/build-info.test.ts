import { describe, expect, it } from 'vitest';
import { buildsDiffer } from './build-info';

describe('buildsDiffer', () => {
  it('flags different commits and tolerates short SHAs or unknown builds', () => {
    expect(buildsDiffer('abc123def456', 'abc123def456')).toBe(false);
    expect(buildsDiffer('abc123def456', 'abc123')).toBe(false);
    expect(buildsDiffer('abc123def456', '999999')).toBe(true);
    expect(buildsDiffer(null, '999999')).toBe(false);
    expect(buildsDiffer('abc123', null)).toBe(false);
  });
});
