import { h, clear, announce } from '../dom.js';
import { cssVar, lossRamp } from '../theme.js';

const W = 960, H = 500;
let landP;
function loadLand() {
  landP ||= fetch('vendor/countries-110m.json').then((r) => r.json()).then((topo) => {
    const countries = topojson.feature(topo, topo.objects.countries);
    countries.features = countries.features.filter((f) => String(f.id) !== '010'); // no Antarctica
    return countries;
  });
  return landP;
}
const svgNS = 'http://www.w3.org/2000/svg';

/** Keeps SVG text near 10-11 screen px however small the drawing is shown: sets --u (user units per screen px). */
export function fitText(svgNode, W, onChange) {
  const apply = () => {
    const cw = svgNode.clientWidth;
    if (!cw) return;
    const u = Math.min(2.8, Math.max(1, W / cw));
    svgNode.style.setProperty('--u', u.toFixed(3));
    if (onChange) onChange(u);
  };
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(apply).observe(svgNode); else apply();
  return apply;
}

const REGIONS = [
  { key: 'world', label: 'World', box: null },
  { key: 'europe', label: 'Europe', box: [[-12, 34], [34, 64]] },
  { key: 'east-asia', label: 'East Asia', box: [[96, 4], [150, 48]] },
  { key: 'north-america', label: 'North America', box: [[-128, 14], [-62, 56]] },
];
const reduceMotion = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/**
 * Bubble + arc map.
 * cfg: { nodes:[{iso3,name,size,shade?,origin?,tip:[lines]}], arcs:[{source,target,value,tip}],
 *        row?: {size, shade, tip, name}, mode:'impact'|'trade', label, onSelect(iso3) }
 * lat/lon come from the nodes ({lat,lon}); nodes without coordinates go to the off-map tile.
 */
export async function worldMap(host, cfg) {
  clear(host);
  host.classList.add('map-host');
  const land = await loadLand();
  const proj = d3.geoNaturalEarth1().fitExtent([[6, 6], [W - 6, H - 6]], { type: 'Sphere' });
  const path = d3.geoPath(proj);
  const impact = cfg.mode === 'impact';

  const svg = d3.create('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('class', 'map-svg')
    .attr('role', 'img').attr('aria-label', cfg.label);
  svg.append('path').attr('class', 'map-sea').attr('d', path({ type: 'Sphere' }));
  const vp = svg.append('g').attr('class', 'vp');
  vp.append('path').attr('class', 'map-grat').attr('d', path(d3.geoGraticule10()));
  vp.append('g').selectAll('path').data(land.features).join('path').attr('class', 'map-land').attr('d', path);

  const located = cfg.nodes.filter((n) => n.lat != null && n.lon != null);
  const unlocated = cfg.nodes.filter((n) => n.lat == null || n.lon == null);
  const offmap = [...unlocated];
  if (cfg.row && !offmap.find((n) => n.iso3 === cfg.row.iso3)) offmap.push(cfg.row);

  const maxSize = d3.max([...located, ...offmap], (n) => n.size) || 1;
  const rMax = impact ? 30 : 24;
  const r = d3.scaleSqrt().domain([0, maxSize]).range([0, rMax]);
  const rad = (n) => Math.max(n.size > 0 ? 2.6 : 1.6, r(n.size));
  const maxShade = d3.max(located.concat(offmap), (n) => n.shade || 0) || 1;
  const fill = d3.scaleQuantize().domain([0, Math.sqrt(maxShade)]).range(lossRamp());
  const fillOf = (n) => (impact ? fill(Math.sqrt(n.shade || 0)) : cssVar('--trade'));

  // Positions with a light collision nudge so Europe stays readable
  const pos = located.map((n) => { const [x, y] = proj([n.lon, n.lat]); return { n, ax: x, ay: y, x, y, r: rad(n) + 1.2 }; });
  const sim = d3.forceSimulation(pos)
    .force('x', d3.forceX((d) => d.ax).strength(0.5))
    .force('y', d3.forceY((d) => d.ay).strength(0.5))
    .force('c', d3.forceCollide((d) => d.r).strength(0.9)).stop();
  for (let i = 0; i < 160; i++) sim.tick();
  const at = Object.fromEntries(pos.map((p) => [p.n.iso3, p]));

  // Arcs
  const arcs = (cfg.arcs || []).filter((a) => at[a.source] && at[a.target] && a.source !== a.target);
  const maxArc = d3.max(arcs, (a) => a.value) || 1;
  const w = d3.scaleSqrt().domain([0, maxArc]).range([0.5, impact ? 7 : 6]);
  const ga = vp.append('g').attr('class', `map-arcs ${impact ? 'loss' : 'trade'}`);
  const arcSel = ga.selectAll('path').data(arcs.slice().sort((a, b) => a.value - b.value)).join('path')
    .attr('class', 'map-arc')
    .attr('d', (a) => {
      const s = at[a.source], t = at[a.target];
      const dx = t.x - s.x, dy = t.y - s.y, dist = Math.hypot(dx, dy) || 1;
      const k = 0.22;
      const cx = (s.x + t.x) / 2 - dy * k, cy = (s.y + t.y) / 2 + dx * k;
      return `M${s.x},${s.y}Q${cx},${cy} ${t.x},${t.y}`;
    })
    .attr('stroke-width', (a) => w(a.value));

  // Leader lines for nudged bubbles
  const leaders = vp.append('g').selectAll('line').data(pos.filter((p) => Math.hypot(p.x - p.ax, p.y - p.ay) > 5)).join('line')
    .attr('class', 'map-leader').attr('x1', (p) => p.ax).attr('y1', (p) => p.ay).attr('x2', (p) => p.x).attr('y2', (p) => p.y);

  // Off-map tile for economies without a location (Rest of world)
  const tile = { x: 14, y: H - 126, w: 262, h: 112 };
  const offG = svg.append('g').attr('class', 'map-off');
  const offPos = {};
  if (offmap.length) {
    offG.append('rect').attr('x', tile.x).attr('y', tile.y).attr('width', tile.w).attr('height', tile.h).attr('rx', 2).attr('class', 'map-off-box');
    offG.append('text').attr('x', tile.x + 10).attr('y', tile.y + 17).attr('class', 'map-off-title').text('No location on a map');
    offG.append('text').attr('x', tile.x + 10).attr('y', tile.y + 31).attr('class', 'map-off-sub').text('Rest of world: all economies outside the 43');
    offmap.forEach((n, i) => {
      const cx = tile.x + 34 + i * 60, cy = tile.y + 62;
      offPos[n.iso3] = { x: cx, y: cy, n };
    });
  }

  // Bubbles: economies with a location live in the zoomable layer, the off-map tile stays fixed.
  const bySize = (a, b) => b.n.size - a.n.size;
  const locNodes = pos.map((p) => ({ n: p.n, x: p.x, y: p.y })).sort(bySize);
  const offNodes = Object.values(offPos).map((p) => ({ n: p.n, x: p.x, y: p.y })).sort(bySize);
  const tipEl = h('div', { class: 'map-tip', role: 'presentation', hidden: true });
  const mkBubbles = (parent, data) => {
    const b = parent.append('g').selectAll('g').data(data).join('g').attr('class', (d) => `map-node${d.n.origin ? ' origin' : ''}${d.n.selected ? ' selected' : ''}`);
    b.append('circle').attr('r', (d) => rad(d.n)).attr('fill', (d) => fillOf(d.n)).attr('class', impact ? 'map-bubble' : 'map-bubble trade');
    b.filter((d) => d.n.origin).append('circle').attr('r', (d) => rad(d.n) + 4).attr('class', 'map-origin-ring');
    return b;
  };
  // Labels live in their own group after every circle, so a neighbour's bubble never covers a label.
  const mkLabels = (parent, data) => {
    const l = parent.append('g').attr('class', 'map-labels').attr('pointer-events', 'none').selectAll('g').data(data).join('g');
    l.append('text').attr('class', 'map-lab').attr('text-anchor', 'middle').text((d) => d.n.iso3);
    return l;
  };
  const bub = mkBubbles(vp, locNodes);
  const bubOff = mkBubbles(offG, offNodes);
  const labs = mkLabels(vp, locNodes);
  const labsOff = mkLabels(offG, offNodes);
  let K = 1, U = 1;
  function layout() {
    const lt = 9 * Math.max(1, U / 1.5) / (1 + (K - 1) * 0.7);
    bub.attr('transform', (d) => `translate(${d.x},${d.y}) scale(${1 / K})`);
    labs.attr('transform', (d) => `translate(${d.x},${d.y}) scale(${1 / K})`);
    labs.select('.map-lab').attr('dy', (d) => rad(d.n) + 10 * U).style('display', (d) => (rad(d.n) >= lt || d.n.origin ? null : 'none'));
    bubOff.attr('transform', (d) => `translate(${d.x},${d.y})`);
    labsOff.attr('transform', (d) => `translate(${d.x},${d.y})`);
    labsOff.select('.map-lab').attr('dy', (d) => rad(d.n) + 10);
    // The fixed tile only fits the world view on a wide screen. On a phone (it would swamp the map) or once zoomed in
    // (it would cover Spain, Portugal, ...) the same facts go in a line under the map instead.
    const useLine = (U > 1.9 || K > 1.001) && offNodes.length > 0;
    offG.style('display', useLine ? 'none' : null);
    offLine.hidden = !useLine;
    const so = Math.min(2.2, U);
    offG.attr('transform', `translate(${tile.x},${tile.y + tile.h}) scale(${so}) translate(${-tile.x},${-(tile.y + tile.h)})`);
    arcSel.attr('stroke-width', (a) => w(a.value) / K);
    leaders.attr('stroke-width', 0.7 / K);
    vp.selectAll('.map-land, .map-grat').attr('stroke-width', 0.5 / K);
  }

  // Zoom: preset regions and +/- buttons; drag pans with a mouse. The wheel is left to the page (Ctrl/Cmd + wheel zooms).
  const zoom = d3.zoom().scaleExtent([1, 10]).translateExtent([[0, 0], [W, H]]).extent([[0, 0], [W, H]])
    .filter((ev) => (ev.type === 'wheel' ? ev.ctrlKey || ev.metaKey : ev.type.startsWith('touch') ? false : !ev.button))
    .on('zoom', (ev) => { K = ev.transform.k; vp.attr('transform', ev.transform); layout(); });
  svg.call(zoom).on('dblclick.zoom', null);
  svg.style('touch-action', 'pan-y pinch-zoom');
  const go = (k, tx, ty, name) => {
    const t = d3.zoomIdentity.translate(tx, ty).scale(k);
    (reduceMotion() ? svg : svg.transition().duration(250)).call(zoom.transform, t);
    if (name) announce(`Map showing ${name}`);
  };
  const region = (r) => {
    if (!r.box) return go(1, 0, 0, 'the whole world');
    const [[x0, y0], [x1, y1]] = [proj(r.box[0]), proj(r.box[1])];
    const bx0 = Math.min(x0, x1), bx1 = Math.max(x0, x1), by0 = Math.min(y0, y1), by1 = Math.max(y0, y1);
    const k = Math.min(10, 0.92 * Math.min(W / (bx1 - bx0), H / (by1 - by0)));
    go(k, W / 2 - k * (bx0 + bx1) / 2, H / 2 - k * (by0 + by1) / 2, r.label);
  };
  const step = (f) => { (reduceMotion() ? svg : svg.transition().duration(200)).call(zoom.scaleBy, f); };
  const bar = h('div', { class: 'map-bar', role: 'group', 'aria-label': 'Map view' },
    ...REGIONS.map((r) => h('button', { type: 'button', class: 'btn btn-sm', onclick: () => region(r) }, r.label)),
    h('span', { class: 'map-zoom' },
      h('button', { type: 'button', class: 'btn btn-sm', 'aria-label': 'Zoom out', onclick: () => step(0.6) }, '\u2212'),
      h('button', { type: 'button', class: 'btn btn-sm', 'aria-label': 'Zoom in', onclick: () => step(1.6) }, '+')));

  const offLine = h('p', { class: 'map-off-line', hidden: true },
    ...offNodes.map((d) => h('span', null, h('strong', null, `${d.n.name || d.n.iso3} `), 'has no map location. ', (d.n.tip || []).slice(1, 3).join(' · '))));
  host.append(bar, svg.node(), offLine, tipEl);
  layout();
  fitText(svg.node(), W, (u) => { U = u; layout(); });

  function show(ev, tipLines) {
    clear(tipEl);
    tipLines.forEach((l, i) => tipEl.append(h(i === 0 ? 'strong' : 'span', null, l), h('br')));
    tipEl.hidden = false;
    const b = host.getBoundingClientRect();
    let x = ev.clientX - b.left + 14, y = ev.clientY - b.top + 14;
    const tw = tipEl.offsetWidth, th = tipEl.offsetHeight;
    if (x + tw > b.width - 4) x = ev.clientX - b.left - tw - 14;
    if (y + th > b.height - 4) y = ev.clientY - b.top - th - 14;
    tipEl.style.transform = `translate(${Math.max(4, x)}px,${Math.max(4, y)}px)`;
  }
  const hide = () => { tipEl.hidden = true; };
  [bub, bubOff].forEach((b) => b.on('pointermove', (ev, d) => show(ev, d.n.tip)).on('pointerleave', hide)
    .on('click', (ev, d) => cfg.onSelect && cfg.onSelect(d.n.iso3)));
  arcSel.on('pointermove', (ev, a) => show(ev, a.tip)).on('pointerleave', hide);

  return { drawnArcs: arcs.length, offmap: offmap.length };
}
