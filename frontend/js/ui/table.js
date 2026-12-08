import { h, nextId, clear, announce } from '../dom.js';
import { chip } from './num.js';

/**
 * Sortable, filterable table.
 * cfg: { caption, columns:[{key,label,num?,value(r),render?(r),kind?,note?,sticky?}], rows, sort:{key,dir},
 *        search(r)->string, searchLabel, extra:[nodes], empty, rowClass?(r), onRow?(r) }
 */
export function dataTable(cfg) {
  const id = nextId('tb');
  let rows = cfg.rows || [];
  let sort = { ...(cfg.sort || { key: cfg.columns[0].key, dir: 'asc' }) };
  let q = '';
  let pred = null;

  const count = h('span', { class: 'tb-count', 'aria-live': 'polite' });
  const search = h('input', {
    class: 'input tb-search', type: 'search', id: `${id}-q`, placeholder: cfg.searchLabel || 'Filter…',
    'aria-label': cfg.searchLabel || 'Filter rows', autocomplete: 'off',
    oninput: (e) => { q = e.target.value.trim().toLowerCase(); body(); },
  });
  const thead = h('thead');
  const tbody = h('tbody');
  const table = h('table', { class: 'tb' }, h('caption', { class: 'sr' }, cfg.caption), thead, tbody);
  const scroller = h('div', { class: 'tb-scroll', tabindex: '0', role: 'region', 'aria-label': `${cfg.caption} (scrollable)` }, table);
  const bar = h('div', { class: 'tb-bar' }, cfg.search ? search : null, ...(cfg.extra || []), count);
  const el = h('div', { class: 'tb-wrap' }, bar, scroller);

  function head() {
    clear(thead);
    const tr = h('tr');
    cfg.columns.forEach((c) => {
      const cur = sort.key === c.key;
      const th = h('th', {
        scope: 'col', class: `${c.num ? 'n' : 't'}${c.sticky ? ' stick' : ''}`,
        'aria-sort': cur ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none',
      }, h('button', {
        type: 'button', class: 'th-btn', onclick: () => {
          sort = { key: c.key, dir: cur ? (sort.dir === 'asc' ? 'desc' : 'asc') : (c.num ? 'asc' : 'asc') };
          head(); body();
          const nb = thead.querySelectorAll('.th-btn')[cfg.columns.indexOf(c)]; if (nb) nb.focus();
          announce(`Sorted by ${c.label}, ${sort.dir === 'asc' ? 'ascending' : 'descending'}`);
        },
      }, h('span', null, c.label), c.kind ? chip(c.kind, c.kindText || c.kind) : null,
      h('span', { class: 'arrow', 'aria-hidden': 'true' }, cur ? (sort.dir === 'asc' ? '▲' : '▼') : '↕')));
      tr.append(th);
    });
    thead.append(tr);
  }

  function body() {
    const col = cfg.columns.find((c) => c.key === sort.key) || cfg.columns[0];
    const dir = sort.dir === 'asc' ? 1 : -1;
    let list = rows.filter((r) => (!q || (cfg.search(r) || '').toLowerCase().includes(q)) && (!pred || pred(r)));
    list = list.slice().sort((a, b) => {
      const x = col.value(a), y = col.value(b);
      if (typeof x === 'string' || typeof y === 'string') return dir * String(x).localeCompare(String(y));
      return dir * ((x ?? 0) - (y ?? 0));
    });
    clear(tbody);
    if (!list.length) {
      tbody.append(h('tr', null, h('td', { colspan: cfg.columns.length, class: 'tb-empty' }, cfg.empty || 'No rows match this filter.')));
    }
    list.forEach((r) => {
      const tr = h('tr', { class: cfg.rowClass ? cfg.rowClass(r) : null });
      cfg.columns.forEach((c, i) => {
        const v = c.render ? c.render(r) : c.value(r);
        const cell = i === 0 ? 'th' : 'td';
        tr.append(h(cell, { class: `${c.num ? 'n' : 't'}${c.sticky ? ' stick' : ''}`, scope: i === 0 ? 'row' : null }, v));
      });
      tbody.append(tr);
    });
    count.textContent = `${list.length} of ${rows.length} rows`;
  }

  head(); body();
  return {
    el,
    setRows(r) { rows = r; body(); },
    setPredicate(fn) { pred = fn; body(); },
    refresh: body,
  };
}
