import { h, clear, replace, announce, toast, debounce, nextId } from '../dom.js';
import { get, del, explain, ApiError } from '../api.js';
import { S, emit, on, describe, TYPE_NAME, cname } from '../state.js';
import { dateTime, money } from '../fmt.js';
import { num, chip } from '../ui/num.js';
import { dataTable } from '../ui/table.js';

const kindOfType = (t) => (t === 'demand_drop' ? 'historical' : 'estimated');
const portNames = {};

export function mountScenarios(root, nav) {
  let rows = [];
  let q = '';
  let confirmId = null;
  const picked = [];
  let table;
  const id = nextId('sc');

  const list = h('div', { class: 'sc-list' });
  const cmp = h('div', { class: 'sc-compare', 'aria-live': 'polite' });
  const cmpBtn = h('button', { type: 'button', class: 'btn btn-primary', disabled: true, onclick: runCompare }, 'Compare selected');
  const hint = h('span', { class: 'sc-hint' }, 'Tick two scenarios to compare them side by side.');
  const search = h('input', { class: 'input tb-search', type: 'search', id: `${id}-q`, placeholder: 'Search saved scenarios by name…', 'aria-label': 'Search saved scenarios by name', autocomplete: 'off',
    oninput: debounce((e) => { q = e.target.value.trim(); load(false); }, 300) });
  const count = h('span', { class: 'tb-count', 'aria-live': 'polite' });

  root.append(h('h1', { class: 'view-h', tabindex: '-1', id: 'view-scenarios-h' }, 'Scenarios'),
    h('p', { class: 'view-lede' }, 'Saved runs. Open one to see its full result again, tick two to compare, or export the numbers as CSV.'),
    h('div', { class: 'tb-bar' }, search, cmpBtn, hint, count), list, cmp);

  const words = (r) => describe(r.type, { ...r.params, port_name: portNames[r.id] }, null);

  function refreshCmp() {
    cmpBtn.disabled = picked.length !== 2;
    hint.textContent = picked.length === 2 ? 'Two selected. Untick one to choose differently.' : picked.length === 1 ? 'Tick one more to compare.' : 'Tick two scenarios to compare them side by side.';
    list.querySelectorAll('input.pick').forEach((c) => { c.disabled = picked.length >= 2 && !c.checked; });
  }

  function buildTable() {
    table = dataTable({
      caption: 'Saved scenarios', rows, sort: { key: 'created_at', dir: 'desc' }, empty: 'No scenario matches that name.',
      columns: [
        { key: 'name', label: 'Name', sticky: true, value: (r) => r.name, render: (r) => h('span', { class: 'sc-name' }, r.name) },
        { key: 'pick', label: 'Compare', value: (r) => (picked.includes(r.id) ? 0 : 1), render: (r) => h('input', {
          class: 'pick', type: 'checkbox', 'aria-label': `Select ${r.name} for comparison`, checked: picked.includes(r.id) ? true : null, disabled: picked.length >= 2 && !picked.includes(r.id) ? true : null,
          onchange: (e) => { if (e.target.checked) picked.push(r.id); else picked.splice(picked.indexOf(r.id), 1); refreshCmp(); } }) },
        { key: 'type', label: 'Type', value: (r) => r.type, render: (r) => TYPE_NAME[r.type] },
        { key: 'shock', label: 'Shock', value: (r) => words(r), render: (r) => h('span', { class: 'sc-words' }, words(r)) },
        { key: 'created_at', label: 'Saved', value: (r) => r.created_at, render: (r) => h('span', { class: 'nowrap' }, dateTime(r.created_at)) },
        { key: 'd_output', label: 'World output change', num: true, kind: null, value: (r) => r.summary.d_output, render: (r) => num(r.summary.d_output, { kind: kindOfType(r.type) }) },
        { key: 'pct', label: 'Share of world output', num: true, value: (r) => r.summary.pct_world_output, render: (r) => num(r.summary.pct_world_output, { f: 'pct', kind: kindOfType(r.type) }) },
        { key: 'act', label: 'Actions', value: () => 0, render: (r) => actions(r) },
      ],
    });
    replace(list, table.el);
    table.el.querySelectorAll('.th-btn').forEach((b) => { if (['Compare', 'Actions'].includes(b.firstChild.textContent)) { b.disabled = true; b.querySelector('.arrow').hidden = true; } });
  }

  function actions(r) {
    if (confirmId === r.id) {
      return h('span', { class: 'confirm', role: 'group', 'aria-label': `Confirm deleting ${r.name}` },
        h('span', { class: 'confirm-t' }, 'Delete for good?'),
        h('button', { type: 'button', class: 'btn btn-danger btn-sm', 'data-confirm': r.id, onclick: () => doDelete(r) }, 'Delete'),
        h('button', { type: 'button', class: 'btn btn-sm', onclick: () => { confirmId = null; table.refresh(); focusAct(r.id, 'del'); } }, 'Keep'));
    }
    return h('span', { class: 'row-actions' },
      h('button', { type: 'button', class: 'btn btn-sm', onclick: () => open(r) }, 'Open'),
      h('a', { class: 'btn btn-sm', href: `/api/scenarios/${r.id}/export.csv`, download: `scenario-${r.id}.csv`, 'aria-label': `Export ${r.name} as CSV`, onclick: () => toast(`Downloading CSV for “${r.name}”`) }, 'CSV'),
      h('button', { type: 'button', class: 'btn btn-sm', 'data-del': r.id, 'aria-label': `Delete ${r.name}`, onclick: () => { confirmId = r.id; table.refresh(); const b = root.querySelector('[data-confirm]'); if (b) b.focus(); } }, 'Delete'));
  }
  function focusAct(rid) { const b = root.querySelector(`[data-del="${rid}"]`); if (b) b.focus(); }

  async function open(r) {
    try {
      const sc = await get(`/api/scenarios/${r.id}`);
      emit('open-scenario', sc);
    } catch (e) { toast(explain(e), 'err'); }
  }

  async function doDelete(r) {
    try {
      await del(`/api/scenarios/${r.id}`);
      confirmId = null;
      const i = picked.indexOf(r.id); if (i >= 0) picked.splice(i, 1);
      rows = rows.filter((x) => x.id !== r.id);
      table.setRows(rows); refreshCmp(); clear(cmp);
      count.textContent = `${rows.length} saved`;
      toast(`Deleted “${r.name}”`); announce(`Deleted ${r.name}`);
      if (!rows.length) load(false);
      else search.focus();
    } catch (e) { toast(explain(e), 'err'); confirmId = null; table.refresh(); }
  }

  async function load(showSkel = true) {
    if (showSkel) replace(list, h('div', { class: 'loading', role: 'status' }, h('div', { class: 'skel skel-tab' }), h('div', { class: 'skel skel-tab' })));
    try {
      rows = await get(`/api/scenarios${q ? `?q=${encodeURIComponent(q)}` : ''}`);
      for (let i = picked.length - 1; i >= 0; i--) if (!rows.find((r) => r.id === picked[i])) picked.splice(i, 1);
      count.textContent = `${rows.length} ${q ? 'match' + (rows.length === 1 ? '' : 'es') : 'saved'}`;
      if (!rows.length) {
        replace(list, q
          ? h('div', { class: 'state-empty' }, h('p', null, `No saved scenario has “${q}” in its name.`))
          : h('div', { class: 'state-empty' }, h('h2', { class: 'panel-title' }, 'Nothing saved yet'), h('p', null, 'Run a shock on the model page, then choose Save as scenario above its results. Saved scenarios appear here for reopening, comparison and CSV export.'), h('a', { class: 'btn btn-primary', href: '#/model' }, 'Go to the shock model')));
        refreshCmp(); return;
      }
      buildTable(); refreshCmp();
      rows.filter((r) => r.type === 'port_closure' && !portNames[r.id]).forEach(async (r) => {
        try { const sc = await get(`/api/scenarios/${r.id}`); portNames[r.id] = sc.result && sc.result.resolved ? sc.result.resolved.port : r.params.port_id; table && table.refresh(); } catch { /* keep id */ }
      });
    } catch (e) {
      replace(list, h('div', { class: 'state-err', role: 'alert' }, h('h2', { class: 'panel-title' }, e instanceof ApiError && e.kind === 'down' ? 'The server is not responding' : 'Could not load scenarios'), h('p', null, explain(e)),
        h('button', { type: 'button', class: 'btn btn-primary', onclick: () => load() }, 'Try again')));
    }
  }

  async function runCompare() {
    const [a, b] = picked;
    replace(cmp, h('div', { class: 'loading', role: 'status' }, h('div', { class: 'skel skel-tab' })));
    cmpBtn.disabled = true;
    try {
      const d = await get(`/api/compare?a=${a}&b=${b}`);
      renderCompare(d);
      cmp.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      announce(`Comparing ${d.a.name} with ${d.b.name}`);
    } catch (e) { replace(cmp, h('div', { class: 'state-err', role: 'alert' }, h('p', null, explain(e)))); }
    finally { refreshCmp(); }
  }

  function side(tag, s) {
    const k = kindOfType(s.type);
    const collapsed = Math.abs(s.band.high - s.band.low) < 1;
    return h('div', { class: 'cmp-side' }, h('h3', { class: 'sub-h' }, `${tag}: ${s.name}`), h('p', { class: 'small' }, TYPE_NAME[s.type]),
      h('div', { class: 'fig' }, h('span', { class: 'fig-t' }, 'World output change'), h('span', { class: 'fig-v' }, num(s.summary.d_output, { kind: k })), chip(k)),
      h('div', { class: 'fig' }, h('span', { class: 'fig-t' }, 'World value-added change'), h('span', { class: 'fig-v sm' }, num(s.summary.d_va, { kind: k }))),
      h('div', { class: 'fig' }, h('span', { class: 'fig-t' }, 'Share of world output'), h('span', { class: 'fig-v sm' }, num(s.summary.pct_world_output, { f: 'pct', kind: k }))),
      h('p', { class: 'small' }, collapsed ? 'No band: exact under the model’s assumptions.' : h('span', null, 'Range ', num(s.band.high, { kind: k }), ' to ', num(s.band.low, { kind: k }))));
  }

  function renderCompare(d) {
    const ka = kindOfType(d.a.type), kb = kindOfType(d.b.type);
    const max = Math.max(...d.countries.map((c) => Math.max(Math.abs(c.a_d_output), Math.abs(c.b_d_output))), 1);
    const bar = (v, kind) => h('span', { class: 'bar-cell' }, h('span', { class: `inbar${kind === 'estimated' ? ' est' : ''}`, 'aria-hidden': 'true' }, h('i', { style: `width:${(Math.abs(v) / max) * 100}%` })), num(v, { kind }));
    const t = dataTable({
      caption: `Output change by economy: ${d.a.name} (A) against ${d.b.name} (B)`, rows: d.countries, sort: { key: 'gap', dir: 'desc' },
      search: (r) => `${r.name} ${r.iso3}`, searchLabel: 'Filter economies…',
      columns: [
        { key: 'name', label: 'Economy', sticky: true, value: (r) => r.name, render: (r) => h('span', null, r.name, ' ', h('span', { class: 'code' }, r.iso3)) },
        { key: 'a', label: 'A: output change', num: true, kind: ka, value: (r) => r.a_d_output, render: (r) => bar(r.a_d_output, ka) },
        { key: 'ap', label: 'A: % of own', num: true, kind: ka, value: (r) => r.a_pct_output, render: (r) => num(r.a_pct_output, { f: 'pct', kind: ka }) },
        { key: 'b', label: 'B: output change', num: true, kind: kb, value: (r) => r.b_d_output, render: (r) => bar(r.b_d_output, kb) },
        { key: 'bp', label: 'B: % of own', num: true, kind: kb, value: (r) => r.b_pct_output, render: (r) => num(r.b_pct_output, { f: 'pct', kind: kb }) },
        { key: 'gap', label: 'B minus A', num: true, value: (r) => Math.abs(r.diff), render: (r) => num(r.diff, { signed: true }) },
      ],
    });
    replace(cmp, h('section', { 'aria-labelledby': `${id}-cmp-h` },
      h('h2', { id: `${id}-cmp-h`, class: 'panel-title', tabindex: '-1' }, 'Side by side'),
      h('div', { class: 'cmp-grid' }, side('A', d.a), side('B', d.b)),
      h('p', { class: 'tab-note' }, 'B minus A: a positive number means B loses less output than A in that economy; a negative number means B loses more. Sorted by the size of the gap. Rest of world is included.'),
      t.el));
  }

  on('scenarios-changed', () => { if (!root.hidden) load(false); else root.dataset.stale = '1'; });
  return { onShow() { if (root.dataset.stale || !rows.length) { delete root.dataset.stale; } load(!rows.length); } };
}
