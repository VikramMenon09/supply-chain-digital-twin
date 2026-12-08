import { h, nextId, clear } from '../dom.js';

/**
 * Filterable checklist with quick selects. Value: Set of item values.
 * cfg: { legend, items:[{value,label,sub?,tag?}], quick:[{label, pick(item)->bool}], onChange(set), initial:Set }
 */
export function checklist(cfg) {
  const id = nextId('cl');
  const sel = new Set(cfg.initial || []);
  let q = '';
  const listEl = h('div', { class: 'cl-list', role: 'group', 'aria-label': cfg.legend });
  const countEl = h('span', { class: 'cl-count', 'aria-live': 'polite' });
  const search = h('input', {
    class: 'input', type: 'search', placeholder: cfg.searchPlaceholder || 'Filter list…', 'aria-label': `Filter ${cfg.legend}`,
    oninput: (e) => { q = e.target.value.trim().toLowerCase(); draw(); },
  });
  const quick = h('div', { class: 'cl-quick' },
    ...(cfg.quick || []).map((qk) => h('button', {
      type: 'button', class: 'btn btn-sm', onclick: () => { sel.clear(); cfg.items.filter(qk.pick).forEach((i) => sel.add(i.value)); draw(); fire(); },
    }, qk.label)),
    h('button', { type: 'button', class: 'btn btn-sm', onclick: () => { sel.clear(); draw(); fire(); } }, 'Clear'));

  function fire() { countEl.textContent = `${sel.size} of ${cfg.items.length} selected`; cfg.onChange && cfg.onChange(new Set(sel)); }

  function draw() {
    clear(listEl);
    const shown = cfg.items.filter((i) => !q || `${i.label} ${i.value} ${i.sub || ''}`.toLowerCase().includes(q));
    shown.forEach((i) => {
      const cid = `${id}-${i.value}`;
      listEl.append(h('label', { class: 'cl-row', for: cid },
        h('input', {
          id: cid, type: 'checkbox', checked: sel.has(i.value) ? true : null,
          onchange: (e) => { e.target.checked ? sel.add(i.value) : sel.delete(i.value); fire(); },
        }),
        h('span', { class: 'cl-label' }, i.label),
        i.tag ? h('span', { class: 'tag' }, i.tag) : null,
        h('span', { class: 'cl-code' }, i.value)));
    });
    if (!shown.length) listEl.append(h('div', { class: 'cl-none' }, 'Nothing matches.'));
    countEl.textContent = `${sel.size} of ${cfg.items.length} selected`;
  }
  draw();
  const el = h('div', { class: 'cl' }, search, quick, listEl, countEl);
  return { el, get value() { return new Set(sel); }, set(s) { sel.clear(); s.forEach((v) => sel.add(v)); draw(); } };
}
