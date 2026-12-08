import { h } from '../dom.js';
import { money, moneyExact, pct, pctExact, MINUS } from '../fmt.js';

// kind: 'historical' | 'estimated' | 'cached' | null
export function chip(kind, text) {
  return h('span', { class: `chip chip-${kind}` }, h('i', { class: 'sw', 'aria-hidden': 'true' }), text || kind);
}

const KIND_TITLE = {
  historical: 'historical: from the 2014 table or reported trade data',
  cached: 'cached: copied from a public source on the date shown',
  estimated: 'estimated: depends on an adjustable assumption',
};

// A figure. Both the short and the exact text are in the DOM; body.exact toggles which shows.
export function num(v, { f = 'money', kind = null, signed = false } = {}) {
  const isMoney = f === 'money';
  const shortT = isMoney ? money(v) : pct(v);
  const exactT = isMoney ? `${moneyExact(v)} mn` : pctExact(v);
  const cls = ['num'];
  if (typeof v === 'number' && v < -0.00005) cls.push('neg');
  else if (typeof v === 'number' && v > 0.00005) { cls.push('pos'); }
  if (kind) cls.push(`k-${kind}`);
  let s = shortT;
  if (signed && v > 0) s = `+${s}`;
  const title = `${exactT}${isMoney ? ' US$' : ''}${kind ? ` · ${KIND_TITLE[kind] || kind}` : ''}`;
  return h('span', { class: cls.join(' '), title },
    h('span', { class: 's' }, s),
    h('span', { class: 'x' }, signed && v > 0 ? `+${exactT}` : exactT));
}

export function legend() {
  return h('div', { class: 'legend', role: 'group', 'aria-label': 'How data labels look' },
    h('span', { class: 'legend-item' }, chip('historical'), h('span', null, 'solid: from the 2014 table or reported data')),
    h('span', { class: 'legend-item' }, chip('cached'), h('span', null, 'outlined: copied from a public source')),
    h('span', { class: 'legend-item' }, chip('estimated'), h('span', null, 'hatched, italic: depends on an assumption')));
}

export { MINUS };
