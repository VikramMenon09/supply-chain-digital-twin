import { h, clear, replace, nextId, announce, debounce } from '../dom.js';
import { cssVar } from '../theme.js';
import { get, explain, ApiError } from '../api.js';
import { S, cname, sname } from '../state.js';
import { money, int } from '../fmt.js';
import { chip, num } from '../ui/num.js';
import { dataTable } from '../ui/table.js';
import { worldMap, fitText } from '../ui/worldmap.js';
import { tabs } from '../ui/tabs.js';

const pretty = (p, layer) => {
  if (p === 'all') return 'All products';
  if (p === 'goods') return 'All goods sectors (A, B, C)';
  if (layer === 'wiod') return `${sname(p).trim()} (${p})`;
  return p.replace(/^(\d+)-(\d+)_/, 'HS $1–$2 ').replace(/_/g, ' ').replace(/^([A-Za-z]+)$/, '$1 (group)');
};

function circleNet(host, nodes, edges, label) {
  clear(host);
  const W = 640, H = 560, cx = W / 2, cy = H / 2 - 4, R = 214;
  const sorted = nodes.slice().sort((a, b) => b.exports - a.exports);
  const maxE = d3.max(sorted, (n) => n.exports) || 1;
  const rs = d3.scaleSqrt().domain([0, maxE]).range([2.5, 17]);
  const at = {};
  sorted.forEach((n, i) => { const a = (i / sorted.length) * 2 * Math.PI - Math.PI / 2; at[n.iso3] = { n, a, x: cx + R * Math.cos(a), y: cy + R * Math.sin(a) }; });
  const valid = edges.filter((e) => at[e.source] && at[e.target] && e.source !== e.target);
  const maxV = d3.max(valid, (e) => e.value) || 1;
  const w = d3.scaleSqrt().domain([0, maxV]).range([0.4, 7]);
  const svg = d3.create('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('class', 'circ-svg').attr('role', 'img').attr('aria-label', label);
  svg.append('circle').attr('cx', cx).attr('cy', cy).attr('r', R).attr('class', 'circ-ring');
  const tip = h('div', { class: 'map-tip', hidden: true });
  const show = (ev, lines) => {
    clear(tip); lines.forEach((l, i) => tip.append(h(i ? 'span' : 'strong', null, l), h('br'))); tip.hidden = false;
    const b = host.getBoundingClientRect(); let x = ev.clientX - b.left + 14, y = ev.clientY - b.top + 14;
    if (x + tip.offsetWidth > b.width - 4) x = ev.clientX - b.left - tip.offsetWidth - 14;
    tip.style.transform = `translate(${Math.max(4, x)}px,${Math.max(4, y)}px)`;
  };
  svg.append('g').attr('class', 'map-arcs trade').selectAll('path').data(valid.slice().sort((a, b) => a.value - b.value)).join('path')
    .attr('class', 'map-arc').attr('stroke-width', (e) => w(e.value))
    .attr('d', (e) => { const s = at[e.source], t = at[e.target]; return `M${s.x},${s.y}Q${cx + (s.x + t.x - 2 * cx) * 0.18},${cy + (s.y + t.y - 2 * cy) * 0.18} ${t.x},${t.y}`; })
    .on('pointermove', (ev, e) => show(ev, [`${cname(e.source)} → ${cname(e.target)}`, `${money(e.value)} US$`])).on('pointerleave', () => { tip.hidden = true; });
  const g = svg.append('g').selectAll('g').data(Object.values(at)).join('g').attr('transform', (d) => `translate(${d.x},${d.y})`).attr('class', 'map-node');
  g.append('circle').attr('r', (d) => rs(d.n.exports)).attr('fill', cssVar('--trade')).attr('class', 'map-bubble trade');
  g.append('text').attr('class', 'circ-lab').attr('text-anchor', (d) => (Math.cos(d.a) > 0.2 ? 'start' : Math.cos(d.a) < -0.2 ? 'end' : 'middle'))
    .attr('x', (d) => Math.cos(d.a) * (rs(d.n.exports) + 6)).attr('y', (d) => Math.sin(d.a) * (rs(d.n.exports) + 6) + 4).text((d) => d.n.iso3);
  g.on('pointermove', (ev, d) => show(ev, [`${d.n.name} (${d.n.iso3})`, `Exports ${money(d.n.exports)} US$`, `Imports ${money(d.n.imports)} US$`])).on('pointerleave', () => { tip.hidden = true; });
  host.append(svg.node(), tip);
  fitText(svg.node(), W);
  return valid.length;
}

export function mountTrade(root) {
  const st = { layer: 'wiod', year: 2014, product: 'all', top: 100, view: 'map' };
  let ctrl;
  const id = nextId('tr');
  const out = h('div', { class: 'tr-out' });
  const status = h('p', { class: 'tr-status', 'aria-live': 'polite' });
  const prodSel = h('select', { class: 'input', id: `${id}-prod`, onchange: (e) => { st.product = e.target.value; load(); } });
  const yearSel = h('select', { class: 'input', id: `${id}-year`, onchange: (e) => { st.year = Number(e.target.value); st.product = 'all'; load(); } });
  const topIn = h('input', { class: 'input num-in', id: `${id}-top`, type: 'text', inputmode: 'numeric', value: String(st.top), 'aria-describedby': `${id}-top-help ${id}-top-err` });
  const topErr = h('div', { class: 'err', id: `${id}-top-err`, hidden: true });
  const applyTop = () => {
    const n = Number(topIn.value.trim());
    if (!Number.isInteger(n) || n < 5 || n > 500) { topErr.textContent = 'Enter a whole number from 5 to 500.'; topErr.hidden = false; topIn.setAttribute('aria-invalid', 'true'); return; }
    topErr.hidden = true; topIn.removeAttribute('aria-invalid'); if (n !== st.top) { st.top = n; load(); }
  };
  topIn.addEventListener('input', debounce(applyTop, 450));
  topIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); applyTop(); } });

  const layerName = `${id}-layer`;
  const layerOpt = (v, t, sub) => h('label', { class: 'seg-opt wide' }, h('input', { type: 'radio', name: layerName, value: v, checked: st.layer === v ? true : null, onchange: () => { st.layer = v; st.product = 'all'; syncYear(); load(); } }), h('span', null, t, h('small', null, sub)));
  const viewName = `${id}-view`;
  const viewOpt = (v, t) => h('label', { class: 'seg-opt' }, h('input', { type: 'radio', name: viewName, value: v, checked: st.view === v ? true : null, onchange: () => { st.view = v; if (last) render(last); } }), h('span', null, t));

  const yearField = h('div', { class: 'field' }, h('label', { class: 'lab', for: yearSel.id }, 'Year'), yearSel);
  const controls = h('div', { class: 'tr-controls' },
    h('fieldset', { class: 'seg', 'aria-label': 'Data layer' }, h('legend', { class: 'sr' }, 'Data layer'),
      layerOpt('wiod', 'Model flows', 'WIOD 2014 table'), layerOpt('wits', 'Reported trade', 'World Bank WITS')),
    yearField,
    h('div', { class: 'field' }, h('label', { class: 'lab', for: prodSel.id }, 'Product group'), prodSel),
    h('div', { class: 'field narrow' }, h('label', { class: 'lab', for: topIn.id }, 'Largest flows'), topIn, h('div', { class: 'help', id: `${id}-top-help` }, '5 to 500'), topErr),
    h('fieldset', { class: 'seg', 'aria-label': 'Layout' }, h('legend', { class: 'sr' }, 'Layout'), viewOpt('map', 'Map'), viewOpt('circle', 'Circle')));

  function syncYear() {
    clear(yearSel);
    if (st.layer === 'wiod') { yearSel.append(h('option', { value: '2014' }, '2014 (fixed)')); yearSel.disabled = true; st.year = 2014; }
    else {
      const ys = (S.health && S.health.wits && S.health.wits.years) || [2022];
      ys.slice().sort((a, b) => b - a).forEach((y) => yearSel.append(h('option', { value: String(y) }, String(y))));
      if (!ys.includes(st.year)) st.year = Math.max(...ys);
      yearSel.value = String(st.year); yearSel.disabled = false;
    }
  }

  root.append(h('h1', { class: 'view-h', tabindex: '-1', id: 'view-trade-h' }, 'Trade explorer'),
    h('p', { class: 'view-lede' }, 'The bilateral trade network the model sits on. Switch between the 2014 flows implied by the input-output table and merchandise exports as reported to the World Bank.'),
    controls, status, out);
  syncYear();

  let last = null;
  async function load() {
    if (ctrl) ctrl.abort();
    ctrl = new AbortController();
    const my = ctrl;
    status.textContent = 'Loading network…';
    replace(out, h('div', { class: 'loading', role: 'status' }, h('div', { class: 'skel skel-map' })));
    const q = new URLSearchParams({ layer: st.layer, product: st.product, top: String(st.top) });
    if (st.layer === 'wits') q.set('year', String(st.year));
    try {
      const d = await get(`/api/network?${q}`, { signal: my.signal });
      last = d; render(d);
    } catch (e) {
      if (e.name === 'AbortError') return;
      status.textContent = '';
      replace(out, h('div', { class: 'state-err', role: 'alert' }, h('h2', { class: 'panel-title' }, e instanceof ApiError && e.kind === 'down' ? 'The server is not responding' : 'Could not load the network'),
        h('p', null, explain(e)), h('button', { type: 'button', class: 'btn btn-primary', onclick: load }, 'Try again')));
    }
  }

  function render(d) {
    status.textContent = '';
    if (d.status === 'unavailable') {
      replace(out, h('div', { class: 'state-empty' }, h('h2', { class: 'panel-title' }, 'Reported trade is not available for this selection'),
        h('p', null, d.reason || 'No data stored.'), h('p', { class: 'small' }, 'WITS trade data is downloaded in the background, one economy at a time. Start or resume it on the Data page.'),
        h('a', { class: 'btn btn-primary', href: '#/data' }, 'Open Data status')));
      announce('Reported trade is not available for this selection');
      return;
    }
    // product list
    const cur = prodSel.value;
    clear(prodSel);
    d.products.forEach((p) => prodSel.append(h('option', { value: p }, pretty(p, d.layer))));
    prodSel.value = d.products.includes(st.product) ? st.product : 'all';
    st.product = prodSel.value;

    const kind = d.label || 'historical';
    const title = d.layer === 'wiod' ? 'Model flows, WIOD 2014' : `Reported merchandise exports, WITS ${d.year}`;
    const edges = d.edges; const nodes = d.nodes;
    const total = edges.reduce((a, e) => a + e.value, 0);
    const head = h('div', { class: 'tr-head' }, h('h2', { class: 'panel-title' }, title), chip(kind, `${kind}, ${d.year}`),
      h('span', { class: 'tr-sub' }, `${pretty(st.product, d.layer)} · ${edges.length} largest flows, ${money(total)} US$ together`));
    const notes = [];
    if (d.layer === 'wiod') notes.push('Each flow is what the supplier economy delivers to the buyer economy, intermediate plus final use, from the 2014 table. Rest of world is an aggregate and has no map location; the circle layout shows it.');
    else notes.push('Each flow is merchandise exports reported by the exporting economy to its partner, converted to US$ million.');
    if (d.coverage) notes.push(`Coverage: ${d.coverage.reporters_ingested} of ${d.coverage.reporters_total} reporting economies ingested. ${d.coverage.note.charAt(0).toUpperCase()}${d.coverage.note.slice(1)}.`);
    const cov = h('div', { class: `note-box${d.coverage && d.coverage.reporters_ingested < d.coverage.reporters_total ? ' warn' : ''}` }, ...notes.map((n) => h('p', null, n)));

    const viz = h('div', { class: 'tr-viz' });
    const rowNode = nodes.find((n) => n.lat == null || n.lon == null);
    const nodeTip = (n) => [`${n.name} (${n.iso3})`, `Exports ${money(n.exports)} US$`, `Imports ${money(n.imports)} US$${d.layer === 'wits' ? ' (partner-reported)' : ''}`];
    if (st.view === 'map') {
      const located = nodes.filter((n) => n.lat != null).map((n) => ({ ...n, size: n.exports, tip: nodeTip(n) }));
      const row = rowNode ? { ...rowNode, size: rowNode.exports, tip: nodeTip(rowNode) } : null;
      const arcs = edges.map((e) => ({ ...e, tip: [`${cname(e.source)} → ${cname(e.target)}`, `${money(e.value)} US$`] }));
      worldMap(viz, { nodes: located, row, arcs, mode: 'trade', label: `Map of the ${edges.length} largest bilateral trade flows. Largest exporters: ${nodes.slice().sort((a, b) => b.exports - a.exports).slice(0, 3).map((n) => n.name).join(', ')}.` });
    } else {
      circleNet(viz, nodes, edges, `Circle diagram of the ${edges.length} largest bilateral flows`);
    }
    const hidden = edges.filter((e) => !nodes.find((n) => n.iso3 === e.source && n.lat != null) || !nodes.find((n) => n.iso3 === e.target && n.lat != null)).length;
    const vizNote = h('p', { class: 'map-note' }, st.view === 'map'
      ? `Bubble area is exports; arc width is flow size; arcs bend clockwise from exporter to importer.${hidden ? ` ${hidden} flow${hidden === 1 ? '' : 's'} involving Rest of world cannot be drawn on a map; they are in the table and in the circle layout.` : ''}`
      : 'Economies are ordered around the circle by exports, largest first. Arc width is flow size; arcs run from exporter to importer.');

    const tbs = tabs([
      { key: 'flows', label: 'Flows', build: () => dataTable({
        caption: 'Largest bilateral flows', rows: edges, sort: { key: 'value', dir: 'desc' }, search: (r) => `${cname(r.source)} ${r.source} ${cname(r.target)} ${r.target}`, searchLabel: 'Filter flows by economy…',
        columns: [
          { key: 'source', label: 'Exporter', sticky: true, value: (r) => cname(r.source), render: (r) => h('span', null, cname(r.source), ' ', h('span', { class: 'code' }, r.source)) },
          { key: 'target', label: 'Importer', value: (r) => cname(r.target), render: (r) => h('span', null, cname(r.target), ' ', h('span', { class: 'code' }, r.target)) },
          { key: 'value', label: `Value, ${d.year}`, num: true, kind, value: (r) => r.value, render: (r) => num(r.value, { kind }) },
        ] }).el },
      { key: 'nodes', label: 'Economies', build: () => dataTable({
        caption: 'Economies in this network', rows: nodes, sort: { key: 'exports', dir: 'desc' }, search: (r) => `${r.name} ${r.iso3}`, searchLabel: 'Filter economies…',
        columns: [
          { key: 'name', label: 'Economy', sticky: true, value: (r) => r.name, render: (r) => h('span', null, r.name, ' ', h('span', { class: 'code' }, r.iso3)) },
          { key: 'exports', label: 'Exports', num: true, kind, value: (r) => r.exports, render: (r) => num(r.exports, { kind }) },
          { key: 'imports', label: d.layer === 'wits' ? 'Imports (partner-reported)' : 'Imports', num: true, kind, value: (r) => r.imports, render: (r) => num(r.imports, { kind }) },
          { key: 'bal', label: 'Net exports', num: true, kind, value: (r) => r.exports - r.imports, render: (r) => num(r.exports - r.imports, { kind, signed: true }) },
        ] }).el },
    ], { label: 'Trade tables' });

    replace(out, head, cov, h('div', { class: 'tr-viz-wrap' }, viz, vizNote), tbs.el);
    announce(`${title}: ${edges.length} flows loaded`);
  }

  // Shareable links: #/trade?layer=wits&view=circle&year=2022&product=all&top=60
  function applyQuery(q) {
    let changed = false;
    if (q && q.get('layer') && ['wiod', 'wits'].includes(q.get('layer'))) { st.layer = q.get('layer'); changed = true; }
    if (q && ['map', 'circle'].includes(q.get('view'))) st.view = q.get('view');
    if (q && Number(q.get('top')) >= 5 && Number(q.get('top')) <= 500) { st.top = Number(q.get('top')); topIn.value = String(st.top); changed = true; }
    if (q && q.get('product')) { st.product = q.get('product'); changed = true; }
    if (!changed && !(q && q.get('view'))) return false;
    root.querySelectorAll(`input[name="${layerName}"]`).forEach((i) => { i.checked = i.value === st.layer; });
    root.querySelectorAll(`input[name="${viewName}"]`).forEach((i) => { i.checked = i.value === st.view; });
    syncYear();
    if (q.get('year') && st.layer === 'wits') { st.year = Number(q.get('year')); yearSel.value = String(st.year); }
    return true;
  }
  return { onShow(sub, query) { if (applyQuery(query)) { history.replaceState(null, '', '#/trade'); load(); } else if (!last) load(); else syncYear(); } };
}
