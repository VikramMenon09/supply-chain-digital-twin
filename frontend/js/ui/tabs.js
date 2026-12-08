import { h, nextId } from '../dom.js';

/** tabs([{key,label,build()}], {label, onSelect}) -> {el, select(i)} ; panels built lazily */
export function tabs(defs, opts = {}) {
  const tid = nextId('tabs');
  const tl = h('div', { class: 'tabs', role: 'tablist', 'aria-label': opts.label });
  const panels = h('div', { class: 'tab-panels' });
  const els = defs.map((d, i) => {
    const btn = h('button', { type: 'button', role: 'tab', id: `${tid}-t-${d.key}`, 'aria-controls': `${tid}-p-${d.key}`, 'aria-selected': 'false', tabindex: '-1', class: 'tab' }, d.label);
    const pan = h('div', { role: 'tabpanel', id: `${tid}-p-${d.key}`, 'aria-labelledby': btn.id, hidden: true, tabindex: '0', class: 'tab-panel' });
    btn.addEventListener('click', () => select(i));
    btn.addEventListener('keydown', (e) => {
      const n = defs.length; let j = i;
      if (e.key === 'ArrowRight') j = (i + 1) % n; else if (e.key === 'ArrowLeft') j = (i - 1 + n) % n; else if (e.key === 'Home') j = 0; else if (e.key === 'End') j = n - 1; else return;
      e.preventDefault(); select(j, true);
    });
    tl.append(btn); panels.append(pan);
    return { btn, pan, built: false, def: d };
  });
  function select(i, focus) {
    els.forEach((e, k) => {
      const on = k === i; e.btn.setAttribute('aria-selected', String(on)); e.btn.tabIndex = on ? 0 : -1; e.pan.hidden = !on;
      if (on && (!e.built || e.def.rebuild)) { e.pan.replaceChildren(e.def.build()); e.built = true; }
    });
    if (focus) els[i].btn.focus();
    if (opts.onSelect) opts.onSelect(defs[i].key);
  }
  select(opts.start || 0);
  return { el: h('div', { class: 'tabs-wrap' }, tl, panels), select };
}
