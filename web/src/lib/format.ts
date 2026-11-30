import { planningPreferences } from './planning-preferences';

const dash = '—';
function precision(decimals: number): number {
  return Number.isFinite(decimals)
    ? Math.min(20, Math.max(0, Math.trunc(decimals)))
    : 0;
}
const numberFormats = new Map<number, Intl.NumberFormat>();
function grouped(value: number, decimals: number): string {
  let formatter = numberFormats.get(decimals);
  if (!formatter) {
    formatter = new Intl.NumberFormat('en-IN', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
    numberFormats.set(decimals, formatter);
  }
  return formatter.format(value);
}
/** Formats rupees with Indian grouping; compact lakh/crore values default to two decimals. */
export function formatINR(
  value: number | null | undefined,
  options: { compact?: boolean; decimals?: number } = {},
): string {
  if (value == null || !Number.isFinite(value)) return dash;
  if (value === 0) return '₹0';
  const amount = Math.abs(value);
  const compact =
    options.compact ?? planningPreferences().number_display === 'compact';
  const digits = precision(options.decimals ?? 2);
  const factor = 10 ** digits;
  const roundedLakhs = Math.round((amount / 1e5) * factor) / factor;
  const roundedRupees =
    Math.round(amount * 10 ** precision(options.decimals ?? 0)) /
    10 ** precision(options.decimals ?? 0);
  let body: string;
  if (compact && (amount >= 1e7 || roundedLakhs >= 100))
    body = grouped(amount / 1e7, digits) + ' Cr';
  else if (compact && (amount >= 1e5 || roundedRupees >= 1e5))
    body = grouped(amount / 1e5, digits) + ' L';
  else body = grouped(amount, precision(options.decimals ?? 0));
  const nonzero = /[1-9]/.test(body);
  return (value < 0 && nonzero ? '−' : '') + '₹' + body;
}
/** Formats a signed INR change, with a plus sign for improvements above zero. */
export function formatSignedINR(
  value: number,
  options?: Parameters<typeof formatINR>[1],
) {
  return (
    (Number.isFinite(value) && value > 0 ? '+' : '') + formatINR(value, options)
  );
}

/** Formats the full amount in rupees, retaining paise when present. */
export function formatExactINR(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return dash;
  return formatINR(value, {
    compact: false,
    decimals: Number.isInteger(value) ? 0 : 2,
  });
}

/** Adds the full rupee value to compact money in text-only surfaces such as chart tooltips. */
export function formatINRWithExact(
  value: number | null | undefined,
  options?: Parameters<typeof formatINR>[1],
): string {
  const display = formatINR(value, options);
  const exact = formatExactINR(value);
  return display === exact ? display : `${display} (${exact})`;
}

/** Formats a finite number with en-IN grouping and a true minus sign. */
export function formatNumber(value: number, decimals = 0): string {
  if (!Number.isFinite(value)) return dash;
  return grouped(value, precision(decimals)).replace('-', '−');
}
/** Formats a fraction as a percentage, e.g. 0.063 becomes 6.3%. */
/** Formats a fraction as a percentage; null (for example ROI with no spend) renders as a dash. */
export function formatPct(
  fraction: number | null | undefined,
  decimals = 1,
): string {
  return fraction != null &&
    Number.isFinite(fraction) &&
    Number.isFinite(fraction * 100)
    ? formatNumber(fraction * 100, decimals) + '%'
    : dash;
}
/** Formats inventory counts; the caller supplies the unit label, e.g. room-nights. */
export function formatUnits(n: number, unit: string): string {
  return Number.isFinite(n) ? formatNumber(n) + ' ' + unit : dash;
}
