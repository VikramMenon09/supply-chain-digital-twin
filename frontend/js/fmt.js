// Number formatting. Money is US$ million in the API; losses are negative.
export const MINUS = '−';
const nf = (d) => new Intl.NumberFormat('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const nfs = {};
const fmtN = (v, d) => (nfs[d] ||= nf(d)).format(v);

function sign(v, s) { return (v < 0 ? MINUS : '') + s; }

// Abbreviated: -2.83 tn, -125 bn, -4,481 mn
export function money(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return '–';
  const a = Math.abs(v);
  if (a < 0.05) return '0';
  if (a >= 1e6) return sign(v, `${fmtN(a / 1e6, a >= 1e7 ? 1 : 2)} tn`);
  if (a >= 1e3) return sign(v, `${fmtN(a / 1e3, a >= 1e5 ? 0 : a >= 1e4 ? 1 : 2)} bn`);
  return sign(v, `${fmtN(a, a >= 100 ? 0 : a >= 10 ? 1 : 2)} mn`);
}
// Exact: -2,833,946.08 (US$ million)
export function moneyExact(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return '–';
  return sign(v, fmtN(Math.abs(v), 2));
}
// Percent, already in percent units
export function pct(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return '–';
  const a = Math.abs(v);
  if (a === 0) return '0%';
  const d = a >= 10 ? 1 : a >= 1 ? 2 : a >= 0.01 ? 3 : 4;
  if (a < 0.00005) return `${v < 0 ? MINUS : ''}<0.0001%`;
  return sign(v, `${fmtN(a, d)}%`);
}
export const pctExact = (v) => (v === null || v === undefined ? '–' : `${sign(v, fmtN(Math.abs(v), 6))}%`);
export const int = (v) => fmtN(v, 0);
export const dec = (v, d = 2) => fmtN(v, d);
export function date(iso) {
  if (!iso) return 'not recorded';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toISOString().slice(0, 10);
}
export function dateTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${d.toISOString().slice(0, 10)} ${d.toISOString().slice(11, 16)} UTC`;
}
export const kindOf = (s) => {
  const k = String(s || '').toLowerCase();
  if (k.startsWith('estimated')) return 'estimated';
  if (k.startsWith('cached')) return 'cached';
  if (k.startsWith('historical')) return 'historical';
  return null;
};
