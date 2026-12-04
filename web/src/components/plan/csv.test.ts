import { describe, expect, it, vi } from 'vitest';
import { mockPlan } from '@/mocks/fixtures';
import { buildPlanCsv, downloadPlanCsv } from './csv';

describe('plan CSV download', () => {
  it('quotes commas and newlines, escapes quotes, and neutralizes spreadsheet formulas', () => {
    const line = mockPlan({ budget: 50_000_000 }).lines[0]!;
    const csv = buildPlanCsv([
      {
        ...line,
        destination_name: 'Goa, India',
        product_name: 'Deluxe "suite"\nSea view',
        supplier_name: '=DANGEROUS()',
      },
    ]);
    expect(csv).toContain('"Quote expiry Monday","Order by","Deadline status"');
    expect(csv).toContain(
      '"' + line.buy_by + '","' + line.order_deadline + '","Upcoming"',
    );
    expect(csv).toContain('"Goa, India"');
    expect(csv).toContain('"Deluxe ""suite""\nSea view"');
    expect(csv).toContain('"\'=DANGEROUS()"');
  });
  it('downloads the full CSV as a UTF-8 blob and releases the object URL', async () => {
    const plan = mockPlan({ budget: 50_000_000 });
    const create = vi
      .fn<(blob: Blob | MediaSource) => string>()
      .mockReturnValue('blob:plan-export');
    const revoke = vi.fn();
    const createDescriptor = Object.getOwnPropertyDescriptor(
      URL,
      'createObjectURL',
    );
    const revokeDescriptor = Object.getOwnPropertyDescriptor(
      URL,
      'revokeObjectURL',
    );
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: create,
    });
    Object.defineProperty(URL, 'revokeObjectURL', {
      configurable: true,
      value: revoke,
    });
    let filename = '';
    let href = '';
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function (this: HTMLAnchorElement) {
        filename = this.download;
        href = this.href;
      });
    try {
      downloadPlanCsv(plan.lines, plan.plan_id);
      expect(filename).toBe(`optivoyage-${plan.plan_id}.csv`);
      expect(href).toBe('blob:plan-export');
      expect(document.querySelector('a[download]')).not.toBeInTheDocument();
      const blob = create.mock.calls[0]![0] as Blob;
      expect(blob.type).toBe('text/csv;charset=utf-8');
      const bytes = await new Promise<ArrayBuffer>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result as ArrayBuffer);
        reader.onerror = () => reject(new Error('Could not read exported CSV'));
        reader.readAsArrayBuffer(blob);
      });
      expect([...new Uint8Array(bytes).slice(0, 3)]).toEqual([
        0xef, 0xbb, 0xbf,
      ]);
      const text = new TextDecoder().decode(bytes);
      expect(text.split('\r\n')).toHaveLength(plan.lines.length + 2);
      expect(text).toContain('"Unit cost","Sell price","Spend"');
      await vi.waitFor(() =>
        expect(revoke).toHaveBeenCalledWith('blob:plan-export'),
      );
    } finally {
      click.mockRestore();
      if (createDescriptor)
        Object.defineProperty(URL, 'createObjectURL', createDescriptor);
      else Reflect.deleteProperty(URL, 'createObjectURL');
      if (revokeDescriptor)
        Object.defineProperty(URL, 'revokeObjectURL', revokeDescriptor);
      else Reflect.deleteProperty(URL, 'revokeObjectURL');
    }
  });
});
