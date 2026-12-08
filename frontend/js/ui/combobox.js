import { h, nextId, clear, debounce, announce } from '../dom.js';

/**
 * Accessible single-select combobox.
 * opts: { label, placeholder, help, getOptions(q) -> Promise|Array of
 *   {value, label, sub?, disabled?, reason?}, onSelect(opt|null), minChars?, emptyText, debounceMs }
 */
export function combobox(opts) {
  const id = nextId('cb');
  const input = h('input', {
    id, class: 'input', type: 'text', role: 'combobox', autocomplete: 'off', spellcheck: 'false',
    'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': `${id}-list`,
    placeholder: opts.placeholder || '',
  });
  const list = h('ul', { id: `${id}-list`, class: 'cb-list', role: 'listbox', 'aria-label': opts.label, hidden: true });
  const status = h('div', { class: 'cb-status', hidden: true });
  const clearBtn = h('button', { type: 'button', class: 'cb-clear', 'aria-label': `Clear ${opts.label}`, hidden: true }, '×');
  const wrap = h('div', { class: 'cb' }, input, clearBtn, list, status);
  const field = h('div', { class: 'field' },
    h('label', { for: id, class: 'lab' }, opts.label),
    wrap,
    opts.help ? h('div', { class: 'help', id: `${id}-help` }, opts.help) : null,
    h('div', { class: 'err', id: `${id}-err`, hidden: true }));
  if (opts.help) input.setAttribute('aria-describedby', `${id}-help`);

  let items = [];
  let active = -1;
  let chosen = null;
  let reqN = 0;
  let stale = false; // typed text not yet searched (debounce pending)

  const open = () => { list.hidden = false; input.setAttribute('aria-expanded', 'true'); };
  const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); active = -1; status.hidden = true; };

  function setActive(i) {
    active = i;
    [...list.children].forEach((li, k) => {
      li.classList.toggle('active', k === i);
      if (k === i) { input.setAttribute('aria-activedescendant', li.id); li.scrollIntoView({ block: 'nearest' }); }
    });
  }

  function render() {
    clear(list);
    items.forEach((o, i) => {
      list.append(h('li', {
        id: `${id}-o${i}`, role: 'option', class: `cb-opt${o.disabled ? ' disabled' : ''}`,
        'aria-selected': chosen && chosen.value === o.value ? 'true' : 'false',
        'aria-disabled': o.disabled ? 'true' : null,
        onmousedown: (ev) => { ev.preventDefault(); pick(i); },
      }, h('span', { class: 'cb-main' }, o.label, o.sub ? h('span', { class: 'cb-sub' }, o.sub) : null),
      o.disabled && o.reason ? h('span', { class: 'cb-reason' }, o.reason) : null));
    });
    if (!items.length) {
      status.textContent = opts.emptyText || 'No matches';
      status.hidden = false;
    } else status.hidden = true;
  }

  let pending = null; // the search in flight, so a key pressed while it runs waits for it instead of being lost
  function search(q) {
    const p = runSearch(q);
    pending = p;
    p.then(() => { if (pending === p) pending = null; });
    return p;
  }
  async function runSearch(q) {
    const n = ++reqN;
    stale = false;
    status.textContent = 'Searching…'; status.hidden = false; open();
    try {
      const res = await opts.getOptions(q);
      if (n !== reqN) return;
      items = res;
      render(); open();
      setActive(items.findIndex((o) => !o.disabled));
      announce(`${items.length} result${items.length === 1 ? '' : 's'}`);
    } catch (e) {
      if (n !== reqN) return;
      items = []; clear(list);
      status.textContent = `Search failed: ${e.message}`; status.hidden = false; open();
    }
  }
  const dsearch = debounce(search, opts.debounceMs ?? 120);

  function pick(i) {
    const o = items[i];
    if (!o) return;
    if (o.disabled) { announce(`${o.label} cannot be chosen. ${o.reason || ''}`); return; }
    setValue(o, true);
    close();
  }

  function setValue(o, fire) {
    chosen = o || null;
    input.value = o ? o.label : '';
    clearBtn.hidden = !o;
    showError('');
    if (fire && opts.onSelect) opts.onSelect(chosen);
  }
  function showError(msg) {
    const e = field.querySelector('.err');
    e.textContent = msg; e.hidden = !msg;
    input.toggleAttribute('aria-invalid', !!msg);
    if (msg) input.setAttribute('aria-describedby', `${id}-err${opts.help ? ` ${id}-help` : ''}`);
    else if (opts.help) input.setAttribute('aria-describedby', `${id}-help`);
    else input.removeAttribute('aria-describedby');
  }

  input.addEventListener('input', () => {
    if (chosen) { chosen = null; clearBtn.hidden = true; if (opts.onSelect) opts.onSelect(null); }
    if ((opts.minChars || 0) > input.value.trim().length) { close(); return; }
    stale = true;
    dsearch(input.value.trim());
  });
  input.addEventListener('focus', () => { input.select(); if (!chosen && (opts.minChars || 0) === 0) search(input.value.trim()); });
  input.addEventListener('blur', () => { setTimeout(() => { close(); if (!chosen) { /* leave typed text */ } else input.value = chosen.label; }, 100); });
  input.addEventListener('keydown', (e) => {
    // Typed and pressed Down/Enter inside the debounce window: search now so the key acts on the current text, not a stale list.
    // A second key (Enter after Down) can arrive while that search is still running: wait for it too.
    if ((stale || pending) && (e.key === 'ArrowDown' || e.key === 'Enter') && input.value.trim()) {
      e.preventDefault();
      let p = pending;
      if (stale) { dsearch.cancel(); p = search(input.value.trim()); }
      if (e.key === 'Enter') p.then(() => { if (active >= 0) pick(active); });
      return;
    }
    if (e.key === 'ArrowDown') { e.preventDefault(); if (list.hidden) search(input.value.trim()); else setActive(Math.min(items.length - 1, active + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(Math.max(0, active - 1)); }
    else if (e.key === 'Enter') { if (!list.hidden && active >= 0) { e.preventDefault(); pick(active); } }
    else if (e.key === 'Escape') { if (!list.hidden) { e.stopPropagation(); close(); } }
  });
  clearBtn.addEventListener('click', () => { setValue(null, true); input.focus(); });

  return {
    el: field, input,
    get value() { return chosen; },
    setValue: (o) => setValue(o, false),
    clear: () => setValue(null, false),
    setError: showError,
    focus: () => input.focus(),
  };
}
