import { get } from './api.js';
import { pct as fpct } from './fmt.js';

export const S = { meta: null, health: null, settings: null, result: null, spec: null, savedAs: null };
export const bus = new EventTarget();
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));
export const on = (name, fn) => bus.addEventListener(name, (e) => fn(e.detail));

let metaP;
export function loadMeta(force) {
  if (force) metaP = null;
  metaP ||= get('/api/meta').then((m) => {
    S.meta = m;
    S.byIso = Object.fromEntries(m.countries.map((c) => [c.iso3, c]));
    S.bySector = Object.fromEntries(m.sectors.map((s) => [s.code, s]));
    return m;
  }).catch((e) => { metaP = null; throw e; });
  return metaP;
}
export async function loadHealth() {
  S.health = await get('/api/health');
  emit('health', S.health);
  return S.health;
}
export const cname = (iso) => (S.byIso && S.byIso[iso] ? S.byIso[iso].name : iso);
export const sname = (code) => (S.bySector && S.bySector[code] ? S.bySector[code].name : code);

export const TYPE_NAME = { demand_drop: 'Demand drop', export_ban: 'Export ban', port_closure: 'Port closure' };

const list = (arr, f, max = 3) => {
  const x = arr.map(f);
  return x.length <= max ? x.join(', ') : `${x.slice(0, max).join(', ')} and ${x.length - max} more`;
};
const secWords = (s) => (s === 'all' ? 'all sectors' : s.length === 1 ? sname(s[0]) : `${s.length} sectors (${list(s, (c) => c, 4)})`);

// One plain sentence for a shock. `resolved` is optional (port details from the result).
export function describe(type, p, resolved) {
  if (!p) return '';
  const pc = (f) => `${+(f * 100).toFixed(4)}%`;
  if (type === 'demand_drop') return `${cname(p.country)} final demand falls ${pc(p.pct)}, ${secWords(p.sectors)}`;
  if (type === 'export_ban') {
    const dest = p.destinations === 'all' ? 'all partners' : list(p.destinations, cname, 3);
    return `${cname(p.exporter)} cuts exports of ${secWords(p.sectors)} to ${dest} by ${pc(p.pct)}`;
  }
  if (type === 'port_closure') {
    const name = (resolved && resolved.port) || p.port_name || p.port_id;
    const dir = { both: 'imports and exports', imports: 'imports only', exports: 'exports only' }[p.direction] || p.direction;
    return `${name} closes for ${+p.days} day${+p.days === 1 ? '' : 's'} (${dir})`;
  }
  return type;
}

export function fieldPct(v) { return fpct(v); }
