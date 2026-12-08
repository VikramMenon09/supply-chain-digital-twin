import { h, clear, nextId, announce } from '../dom.js';
import { cssVar } from '../theme.js';
import { S, cname, sname, describe, TYPE_NAME } from '../state.js';
import { money, moneyExact, pct, int, kindOf, MINUS } from '../fmt.js';
import { chip, num, legend } from '../ui/num.js';
import { dataTable } from '../ui/table.js';
import { worldMap } from '../ui/worldmap.js';

// Which label applies to a field of this result.
export function labelFor(res, field) {
  const L = res.labels || {};
  const downEst = kindOf(L.downstream) === 'estimated';
  const bandEst = kindOf(L.band) === 'estimated';
  if (field === 'upstream') return kindOf(L.upstream) === 'estimated' ? 'estimated' : 'historical';
  if (field === 'downstream') return downEst ? 'estimated' : null;
  return downEst || bandEst ? 'estimated' : 'historical';
}

function bandGraphic(res) {
  const { low, central, high } = res.band;
  const est = labelFor(res, 'total') === 'estimated';
  const collapsed = Math.abs(high - low) < Math.max(1, Math.abs(central) * 1e-6);
  const min = Math.min(low, central, high);
  const W = 640, pad = 14;
  const x = d3.scaleLinear().domain([min * 1.06, 0]).range([pad, W - pad]);
  const svg = d3.create('svg').attr('viewBox', `0 0 ${W} 58`).attr('class', 'band-svg').attr('role', 'img')
    .attr('aria-label', collapsed
      ? `World output change ${money(central)} US dollars, no uncertainty band`
      : `World output change between ${money(high)} and ${money(low)}, central ${money(central)}`);
  const pat = svg.append('defs').append('pattern').attr('id', 'hatch').attr('width', 5).attr('height', 5).attr('patternUnits', 'userSpaceOnUse').attr('patternTransform', 'rotate(45)');
  pat.append('rect').attr('width', 5).attr('height', 5).attr('fill', cssVar('--est-soft'));
  pat.append('line').attr('x1', 0).attr('x2', 0).attr('y1', 0).attr('y2', 5).attr('stroke', cssVar('--est')).attr('stroke-width', 1.6);
  svg.append('line').attr('x1', pad).attr('x2', W - pad).attr('y1', 34).attr('y2', 34).attr('class', 'band-axis');
  svg.append('line').attr('x1', x(0)).attr('x2', x(0)).attr('y1', 22).attr('y2', 46).attr('class', 'band-zero');
  svg.append('text').attr('x', x(0)).attr('y', 58 - 4).attr('text-anchor', 'end').attr('class', 'band-zero-t').text('0');
  if (!collapsed) {
    svg.append('rect').attr('x', x(high)).attr('width', x(low) - x(high)).attr('y', 24).attr('height', 20)
      .attr('class', `band-rect${est ? ' est' : ''}`);
    svg.append('line').attr('x1', x(high)).attr('x2', x(high)).attr('y1', 20).attr('y2', 48).attr('class', 'band-cap');
    svg.append('line').attr('x1', x(low)).attr('x2', x(low)).attr('y1', 20).attr('y2', 48).attr('class', 'band-cap');
  }
  svg.append('line').attr('x1', x(central)).attr('x2', x(central)).attr('y1', 14).attr('y2', 54).attr('class', 'band-central');
  svg.append('path').attr('d', `M${x(central) - 5},12 L${x(central) + 5},12 L${x(central)},20 Z`).attr('class', 'band-mark');
  return { svg: svg.node(), collapsed, est };
}

function bandBlock(res) {
  const { low, central, high } = res.band;
  const g = bandGraphic(res);
  const cell = (title, v, sub) => h('div', { class: 'band-cell' }, h('span', { class: 'band-t' }, title),
    num(v, { kind: g.est ? 'estimated' : 'historical' }), sub ? h('span', { class: 'band-s' }, sub) : null);
  return h('div', { class: 'band' },
    h('h3', { class: 'sub-h' }, 'World output change and its range'),
    g.svg,
    g.collapsed
      ? h('div', { class: 'band-row one' }, cell('Central value', central, 'No band: exact under the model’s assumptions'))
      : h('div', { class: 'band-row' },
        cell('Severe end', high, `high pass-through${S.settings ? ` (${S.settings.phi_high})` : ''}`),
        cell('Central', central, 'central assumption'),
        cell('Mild end', low, `low pass-through${S.settings ? ` (${S.settings.phi_low})` : ''}`)),
    g.collapsed ? null : h('p', { class: 'band-note' }, res.units && res.units.band ? `Band: ${res.units.band}.` : ''));
}

function splitBlock(res) {
  const up = res.by_country.reduce((a, c) => a + (c.upstream || 0), 0);
  const down = res.by_country.reduce((a, c) => a + (c.downstream || 0), 0);
  const tot = Math.abs(up) + Math.abs(down) || 1;
  const L = res.labels || {};
  const downModelled = !/not modelled/i.test(L.downstream || '');
  return h('div', { class: 'split' },
    h('h3', { class: 'sub-h' }, 'Where the loss comes from'),
    h('div', { class: 'split-bar', role: 'img', 'aria-label': `Upstream ${money(up)}, downstream ${downModelled ? money(down) : 'not modelled'}` },
      h('span', { class: `sp-up${labelFor(res, 'upstream') === 'estimated' ? ' est' : ''}`, style: `flex:${Math.abs(up) / tot}` }),
      downModelled ? h('span', { class: 'sp-down est', style: `flex:${Math.abs(down) / tot}` }) : null),
    h('div', { class: 'split-row' },
      h('div', null, h('span', { class: 'split-t' }, 'Upstream (suppliers lose sales)'), num(up, { kind: labelFor(res, 'upstream') }), h('span', { class: 'band-s' }, L.upstream || '')),
      downModelled
        ? h('div', null, h('span', { class: 'split-t' }, 'Downstream (buyers lose inputs)'), num(down, { kind: labelFor(res, 'downstream') || 'estimated' }), h('span', { class: 'band-s' }, 'Ghosh allocation, scaled by the pass-through setting'))
        : h('div', null, h('span', { class: 'split-t' }, 'Downstream (buyers lose inputs)'), h('span', { class: 'na' }, 'Not modelled'), h('span', { class: 'band-s' }, 'A demand drop only travels up the supply chain'))));
}

function assumptions(res) {
  const L = res.labels || {};
  return h('aside', { class: 'assump', 'aria-labelledby': 'as-h' },
    h('h3', { id: 'as-h', class: 'sub-h' }, 'Assumptions behind this result'),
    h('ol', { class: 'as-list' }, ...res.assumptions.map((a) => h('li', null, a))),
    res.resolved ? h('p', { class: 'as-res' }, 'Resolved from the port data: ', Object.entries(res.resolved).map(([k, v]) => `${k.replace(/_/g, ' ')} ${typeof v === 'number' ? +v.toFixed(4) : v}`).join(' · ')) : null,
    h('h4', { class: 'as-sub' }, 'Data labels in this result'),
    h('ul', { class: 'lab-list' }, ...Object.entries(L).map(([k, v]) => h('li', null, chip(kindOf(v) || 'historical', kindOf(v) || 'historical'), h('span', { class: 'lab-k' }, k.replace(/_/g, ' ').replace(/^io /, 'IO ')), v !== (kindOf(v) || 'historical') ? h('span', { class: 'lab-v' }, v) : null))),
    legend());
}

function rankList(res) {
  const rows = res.by_country.filter((c) => c.d_output < 0).sort((a, b) => a.d_output - b.d_output).slice(0, 10);
  const max = Math.max(...rows.map((r) => Math.abs(r.d_output)), 1);
  const kind = labelFor(res, 'total');
  return h('div', { class: 'rank' },
    h('h3', { class: 'sub-h' }, 'Largest output losses'),
    h('div', { class: 'rk-head', 'aria-hidden': 'true' }, h('span', null, 'Economy'), h('span', null, 'Output'), h('span', null, '% of own')),
    h('ol', { class: 'rank-list' }, ...rows.map((r) => h('li', null,
      h('span', { class: 'rk-name' }, r.name || cname(r.iso3)),
      h('span', { class: `rk-bar${kind === 'estimated' ? ' est' : ''}`, 'aria-hidden': 'true' }, h('i', { style: `width:${(Math.abs(r.d_output) / max) * 100}%` })),
      num(r.d_output, { kind }),
      h('span', { class: 'rk-pct' }, num(r.pct_output, { f: 'pct', kind }), h('span', { class: 'sr' }, ' of own output'))))));
}

function mapPanel(res, spec) {
  const host = h('div', { class: 'map-box' });
  const note = h('p', { class: 'map-note' });
  const showArcs = h('input', { type: 'checkbox', id: nextId('arc'), checked: true, onchange: () => draw() });
  const arcLabel = h('label', { class: 'check', for: showArcs.id }, showArcs, h('span', null, 'Draw the 25 largest changed trade flows'));
  const origin = spec.type === 'demand_drop' ? spec.params.country : spec.type === 'export_ban' ? spec.params.exporter : (res.resolved && res.resolved.iso3);
  const toNode = (c) => {
    const m = S.byIso[c.iso3] || {};
    const kind = labelFor(res, 'total');
    return {
      iso3: c.iso3, name: c.name, lat: m.lat, lon: m.lon, size: Math.abs(c.d_output), shade: Math.abs(c.pct_output), origin: c.iso3 === origin,
      tip: [`${c.name} (${c.iso3})`, `Output ${money(c.d_output)} US$ (${kind})`, `${pct(c.pct_output)} of its own output`, `Value added ${money(c.d_va)}`,
        c.upstream || c.downstream ? `Upstream ${money(c.upstream)} · downstream ${money(c.downstream)}` : `Upstream ${money(c.upstream)}`],
    };
  };
  async function draw() {
    const nodes = res.by_country.map(toNode);
    const edgesAll = res.edges;
    const withRow = edgesAll.filter((e) => e.source === 'ROW' || e.target === 'ROW');
    const drawable = edgesAll.filter((e) => e.source !== 'ROW' && e.target !== 'ROW').slice(0, 25);
    const arcs = showArcs.checked ? drawable.map((e) => ({
      source: e.source, target: e.target, value: Math.abs(e.d_value),
      tip: [`${cname(e.source)} → ${cname(e.target)}`, `Deliveries change ${money(e.d_value)} US$`],
    })) : [];
    const rowNode = nodes.find((n) => n.iso3 === 'ROW');
    const rest = nodes.filter((n) => n.iso3 !== 'ROW');
    if (rowNode) { rowNode.lat = null; rowNode.lon = null; }
    const info = await worldMap(host, { nodes: rest, row: rowNode, arcs, mode: 'impact',
      label: `Map of output change by economy. Largest: ${res.by_country.slice(0, 3).map((c) => `${c.name} ${money(c.d_output)}`).join(', ')}.` });
    const rowSum = withRow.reduce((a, e) => a + e.d_value, 0);
    note.textContent = `Bubble area is output lost; shade is the share of the economy's own output lost. ${showArcs.checked ? `Arcs run supplier to buyer and bend clockwise from the supplier; ${info.drawnArcs} drawn. ` : ''}${withRow.length ? `${withRow.length} of the ${edgesAll.length} listed flows involve Rest of world (${money(rowSum)} US$ together) and are not drawn because it has no location; see the Flows tab.` : ''}`;
  }
  draw();
  return h('div', { class: 'map-panel' },
    h('div', { class: 'map-tools' }, arcLabel,
      h('div', { class: 'map-key', 'aria-hidden': 'true' }, h('span', null, 'Share of own output lost'), h('i', { class: 'key-ramp' }), h('span', null, 'small'), h('span', { class: 'key-r' }, 'large'))),
    h('div', { class: 'map-wrap' }, host, rankList(res)), note);
}

function economiesPanel(res) {
  const L = res.labels || {};
  const downOn = !/not modelled/i.test(L.downstream || '');
  const maxAbs = Math.max(...res.by_country.map((c) => Math.abs(c.d_output)), 1);
  const kT = labelFor(res, 'total');
  const cols = [
    { key: 'name', label: 'Economy', value: (r) => r.name || cname(r.iso3), sticky: true, render: (r) => h('span', null, r.name || cname(r.iso3), ' ', h('span', { class: 'code' }, r.iso3)) },
    { key: 'd_output', label: 'Output change', num: true, kind: kT, value: (r) => r.d_output, render: (r) => h('span', { class: 'bar-cell' }, h('span', { class: `inbar${kT === 'estimated' ? ' est' : ''}`, 'aria-hidden': 'true' }, h('i', { style: `width:${(Math.abs(r.d_output) / maxAbs) * 100}%` })), num(r.d_output, { kind: kT })) },
    { key: 'pct_output', label: '% of own output', num: true, kind: kT, value: (r) => r.pct_output, render: (r) => num(r.pct_output, { f: 'pct', kind: kT }) },
    { key: 'd_va', label: 'Value-added change', num: true, kind: kT, value: (r) => r.d_va, render: (r) => num(r.d_va, { kind: kT }) },
    { key: 'upstream', label: 'Upstream', num: true, kind: labelFor(res, 'upstream'), value: (r) => r.upstream, render: (r) => num(r.upstream, { kind: labelFor(res, 'upstream') }) },
  ];
  if (downOn) cols.push({ key: 'downstream', label: 'Downstream', num: true, kind: labelFor(res, 'downstream') || 'estimated', value: (r) => r.downstream, render: (r) => num(r.downstream, { kind: labelFor(res, 'downstream') || 'estimated' }) });
  const hide = h('input', { type: 'checkbox', id: nextId('hs'), onchange: (e) => t.setPredicate(e.target.checked ? (r) => Math.abs(r.pct_output) >= 0.01 : null) });
  const t = dataTable({
    caption: 'Output and value-added change by economy', columns: cols, rows: res.by_country, sort: { key: 'd_output', dir: 'asc' },
    search: (r) => `${r.name} ${r.iso3}`, searchLabel: 'Filter economies by name or code…',
    extra: [h('label', { class: 'check', for: hide.id }, hide, h('span', null, 'Hide changes under 0.01% of own output'))],
  });
  return h('div', null, h('p', { class: 'tab-note' }, `All ${res.by_country.length} economies, US$ million shown abbreviated (mn, bn, tn). Negative values are losses. `, downOn ? '' : 'Downstream effects are not modelled for this shock type, so that column is omitted.'), t.el);
}

function sectorsPanel(res) {
  const kT = labelFor(res, 'total');
  const maxAbs = Math.max(...res.by_sector.map((c) => Math.abs(c.d_output)), 1);
  const goods = h('input', { type: 'checkbox', id: nextId('gd'), onchange: (e) => t.setPredicate(e.target.checked ? (r) => (S.bySector[r.code] || {}).is_goods : null) });
  const t = dataTable({
    caption: 'Output change by sector, summed over all economies',
    columns: [
      { key: 'name', label: 'Sector', sticky: true, value: (r) => r.name, render: (r) => h('span', null, (r.name || '').trim(), ' ', h('span', { class: 'code' }, r.code), (S.bySector[r.code] || {}).is_goods ? h('span', { class: 'tag' }, 'goods') : null) },
      { key: 'd_output', label: 'Output change', num: true, kind: kT, value: (r) => r.d_output, render: (r) => h('span', { class: 'bar-cell' }, h('span', { class: `inbar${kT === 'estimated' ? ' est' : ''}`, 'aria-hidden': 'true' }, h('i', { style: `width:${(Math.abs(r.d_output) / maxAbs) * 100}%` })), num(r.d_output, { kind: kT })) },
      { key: 'd_va', label: 'Value-added change', num: true, kind: kT, value: (r) => r.d_va, render: (r) => num(r.d_va, { kind: kT }) },
    ],
    rows: res.by_sector, sort: { key: 'd_output', dir: 'asc' }, search: (r) => `${r.name} ${r.code}`, searchLabel: 'Filter sectors by name or code…',
    extra: [h('label', { class: 'check', for: goods.id }, goods, h('span', null, 'Goods sectors only'))],
  });
  return h('div', null, h('p', { class: 'tab-note' }, `All ${res.by_sector.length} sectors, summed across the 44 economies.`), t.el);
}

function rowsPanel(res) {
  const kT = labelFor(res, 'total');
  const t = dataTable({
    caption: 'Largest output changes by economy and sector',
    columns: [
      { key: 'iso3', label: 'Economy', sticky: true, value: (r) => cname(r.iso3), render: (r) => h('span', null, cname(r.iso3), ' ', h('span', { class: 'code' }, r.iso3)) },
      { key: 'sector', label: 'Sector', value: (r) => r.sector_name, render: (r) => h('span', null, (r.sector_name || '').trim(), ' ', h('span', { class: 'code' }, r.sector_code)) },
      { key: 'd_output', label: 'Output change', num: true, kind: kT, value: (r) => r.d_output, render: (r) => num(r.d_output, { kind: kT }) },
      { key: 'pct_output', label: '% of that sector’s output', num: true, kind: kT, value: (r) => r.pct_output, render: (r) => num(r.pct_output, { f: 'pct', kind: kT }) },
    ],
    rows: res.top_rows, sort: { key: 'd_output', dir: 'asc' }, search: (r) => `${cname(r.iso3)} ${r.iso3} ${r.sector_name} ${r.sector_code}`, searchLabel: 'Filter by economy or sector…',
  });
  return h('div', null, h('p', { class: 'tab-note' }, `The ${res.top_rows.length} largest country-sector losses by absolute size. Rows beyond these are not returned by the model.`), t.el);
}

function flowsPanel(res) {
  const kT = labelFor(res, 'total');
  const t = dataTable({
    caption: 'Largest changes in bilateral deliveries',
    columns: [
      { key: 'source', label: 'From (supplier)', sticky: true, value: (r) => cname(r.source), render: (r) => h('span', null, cname(r.source), ' ', h('span', { class: 'code' }, r.source)) },
      { key: 'target', label: 'To (buyer)', value: (r) => cname(r.target), render: (r) => h('span', null, cname(r.target), ' ', h('span', { class: 'code' }, r.target)) },
      { key: 'd_value', label: 'Change in deliveries', num: true, kind: kT, value: (r) => r.d_value, render: (r) => num(r.d_value, { kind: kT }) },
    ],
    rows: res.edges, sort: { key: 'd_value', dir: 'asc' }, search: (r) => `${cname(r.source)} ${r.source} ${cname(r.target)} ${r.target}`, searchLabel: 'Filter flows by economy…',
  });
  return h('div', null, h('p', { class: 'tab-note' }, `The ${res.edges.length} largest changes in goods and services delivered between pairs of economies. A buyer is the economy using the delivery, whether as input or final demand. Flows involving Rest of world are included here even though they cannot be drawn on the map.`), t.el);
}

/** Full result view. ctx: { onSave(name) -> Promise<{id,name}>, saved } */
export function renderResult(host, res, spec, ctx) {
  clear(host);
  const tid = nextId('r');
  const sentence = describe(spec.type, spec.params, res.resolved);
  const kT = labelFor(res, 'total');

  const saveRow = h('form', { class: 'save-row', hidden: true });
  const nameIn = h('input', { class: 'input', id: `${tid}-name`, type: 'text', maxlength: '80', autocomplete: 'off', 'aria-describedby': `${tid}-name-help`, value: '' });
  const saveErr = h('div', { class: 'err', hidden: true });
  const saveBtn = h('button', { type: 'submit', class: 'btn btn-primary' }, 'Save');
  saveRow.append(h('label', { class: 'lab', for: nameIn.id }, 'Scenario name'), h('div', { class: 'save-ctl' }, nameIn, saveBtn,
    h('button', { type: 'button', class: 'btn', onclick: () => { saveRow.hidden = true; openSave.focus(); } }, 'Cancel')),
  h('div', { class: 'help', id: `${tid}-name-help` }, 'Saving re-runs the shock with the current settings and stores the result so you can reopen, compare and export it.'), saveErr);
  const openSave = h('button', { type: 'button', class: 'btn', onclick: () => { saveRow.hidden = !saveRow.hidden; if (!saveRow.hidden) { nameIn.value = nameIn.value || sentence.slice(0, 70); nameIn.focus(); nameIn.select(); } } }, ctx.saved ? 'Save another copy' : 'Save as scenario');
  const savedNote = h('span', { class: 'saved-note', 'aria-live': 'polite' }, ctx.saved ? `Saved as “${ctx.saved.name}”` : '');
  saveRow.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const name = nameIn.value.trim();
    saveErr.hidden = true;
    if (!name) { saveErr.textContent = 'Give the scenario a name so you can find it later.'; saveErr.hidden = false; nameIn.setAttribute('aria-invalid', 'true'); nameIn.focus(); return; }
    nameIn.removeAttribute('aria-invalid');
    saveBtn.disabled = true; saveBtn.textContent = 'Saving…';
    try {
      const s = await ctx.onSave(name);
      savedNote.textContent = `Saved as “${s.name}” (scenario ${s.id}).`;
      saveRow.hidden = true; openSave.textContent = 'Save another copy'; openSave.focus();
      announce(`Scenario ${s.name} saved`);
    } catch (e) { saveErr.textContent = e.message; saveErr.hidden = false; }
    finally { saveBtn.disabled = false; saveBtn.textContent = 'Save'; }
  });

  const head = h('header', { class: 'r-head' },
    h('div', { class: 'r-title' }, h('h2', { id: tid, class: 'panel-title', tabindex: '-1' }, TYPE_NAME[spec.type]), h('p', { class: 'r-sentence' }, sentence)),
    h('div', { class: 'r-actions' }, savedNote, openSave));

  const figs = h('div', { class: 'figs' },
    h('div', { class: 'fig fig-main' }, h('span', { class: 'fig-t' }, 'World output change'), h('span', { class: 'fig-v' }, num(res.summary.d_output, { kind: kT })), chip(kT, kT === 'estimated' ? 'estimated' : 'historical structure')),
    h('div', { class: 'fig' }, h('span', { class: 'fig-t' }, 'World value-added change'), h('span', { class: 'fig-v' }, num(res.summary.d_va, { kind: kT })), chip(kT)),
    h('div', { class: 'fig' }, h('span', { class: 'fig-t' }, 'Share of world output'), h('span', { class: 'fig-v' }, num(res.summary.pct_world_output, { f: 'pct', kind: kT })), chip(kT)));

  const top = h('div', { class: 'r-top' }, h('div', { class: 'r-left' }, figs, bandBlock(res), splitBlock(res)), assumptions(res));

  // Tabs
  const tabs = [
    ['map', 'Map', () => mapPanel(res, spec)],
    ['economies', 'Economies', () => economiesPanel(res)],
    ['sectors', 'Sectors', () => sectorsPanel(res)],
    ['rows', 'Economy and sector', () => rowsPanel(res)],
    ['flows', 'Trade flows', () => flowsPanel(res)],
  ];
  const tl = h('div', { class: 'tabs', role: 'tablist', 'aria-label': 'Result views' });
  const panels = h('div', { class: 'tab-panels' });
  const els = tabs.map(([key, label, build], i) => {
    const btn = h('button', { type: 'button', role: 'tab', id: `${tid}-t-${key}`, 'aria-controls': `${tid}-p-${key}`, 'aria-selected': 'false', tabindex: '-1', class: 'tab' }, label);
    const pan = h('div', { role: 'tabpanel', id: `${tid}-p-${key}`, 'aria-labelledby': btn.id, hidden: true, tabindex: '0', class: 'tab-panel' });
    let built = false;
    btn.addEventListener('click', () => select(i));
    btn.addEventListener('keydown', (e) => {
      const n = tabs.length; let j = i;
      if (e.key === 'ArrowRight') j = (i + 1) % n; else if (e.key === 'ArrowLeft') j = (i - 1 + n) % n; else if (e.key === 'Home') j = 0; else if (e.key === 'End') j = n - 1; else return;
      e.preventDefault(); select(j, true);
    });
    tl.append(btn); panels.append(pan);
    return { btn, pan, build: () => { if (!built) { pan.append(build()); built = true; } } };
  });
  function select(i, focus) {
    els.forEach((e, k) => { const on = k === i; e.btn.setAttribute('aria-selected', String(on)); e.btn.tabIndex = on ? 0 : -1; e.pan.hidden = !on; if (on) e.build(); });
    if (focus) els[i].btn.focus();
  }
  select(0);

  host.append(h('section', { class: 'result', 'aria-labelledby': tid }, head, saveRow, top, h('div', { class: 'r-tabs' }, tl, panels),
    h('p', { class: 'r-foot' }, `Computed in ${res.elapsed_ms.toFixed(0)} ms from the 2014 table with pass-through and maritime settings in force when it ran. An educational model, not a forecast.`)));
  return host.querySelector(`#${tid}`);
}
