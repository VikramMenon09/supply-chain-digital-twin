import { h, replace, clear, announce } from './dom.js';
import { get, onConnection, explain } from './api.js';
import { S, loadMeta, loadHealth, on, emit } from './state.js';
import { chip } from './ui/num.js';
import { date } from './fmt.js';
import { mountModel } from './views/model.js';
import { mountTrade } from './views/trade.js';
import { mountScenarios } from './views/scenarios.js';
import { mountSettings } from './views/settings.js';
import { mountData } from './views/data.js';

const ROUTES = {
  model: { mount: mountModel, title: 'Shock model' },
  trade: { mount: mountTrade, title: 'Trade explorer' },
  scenarios: { mount: mountScenarios, title: 'Scenarios' },
  settings: { mount: mountSettings, title: 'Settings' },
  data: { mount: mountData, title: 'Data and limits' },
};
const views = {};
let current = null;
let first = true;

// ----- exact toggle -----
const exact = document.getElementById('exact');
exact.checked = localStorage.getItem('exact') === '1';
document.body.classList.toggle('exact', exact.checked);
exact.addEventListener('change', () => {
  document.body.classList.toggle('exact', exact.checked);
  localStorage.setItem('exact', exact.checked ? '1' : '0');
  announce(exact.checked ? 'Showing exact values' : 'Showing abbreviated values');
});

// ----- sources dialog -----
const dlg = document.getElementById('sources');
function openSources(ev) {
  const body = document.getElementById('src-body');
  const srcs = (S.meta && S.meta.sources) || [];
  const hl = S.health;
  replace(body,
    h('p', { class: 'intro-p' }, 'Every figure carries one of three labels. The labels say where a number comes from, not how good it is.'),
    h('ul', { class: 'src-key' },
      h('li', null, chip('historical'), ' Measured data from a published table or customs records, for the year shown.'),
      h('li', null, chip('cached'), ' Copied from a public service on the retrieved date and stored locally.'),
      h('li', null, chip('estimated'), ' Depends on an assumption you can change, such as pass-through or the maritime share.')),
    srcs.length ? h('div', { class: 'src-list' }, ...srcs.map((s) => h('article', { class: 'src' },
      h('h3', null, s.name), h('p', { class: 'src-meta' }, chip(s.label), ` Retrieved: ${s.retrieved ? date(s.retrieved) : 'not recorded (published file)'}`),
      h('p', null, s.note),
      h('p', { class: 'small' }, 'Licence: ', s.licence, '.'),
      h('p', { class: 'small' }, h('a', { href: s.url, target: '_blank', rel: 'noopener noreferrer' }, s.url), ' (opens the source site; the app itself works offline)')))) : h('p', null, 'Source details could not be loaded. Is the server running?'),
    h('p', { class: 'small' }, `Unit: ${S.meta ? S.meta.unit : 'US$ million'}. mn, bn and tn mean million, billion (thousand million) and trillion (million million) US dollars.`),
    hl ? h('p', { class: 'small' }, `PortWatch: ${hl.ports.count.toLocaleString('en-US')} ports, retrieved ${date(hl.ports.retrieved)}. WITS: ${hl.wits.done} of ${hl.wits.total} economy-years downloaded (${hl.wits.status}).`) : null);
  dlg.showModal();
  dlg._opener = ev && ev.currentTarget;
}
document.getElementById('src-btn').addEventListener('click', openSources);
document.getElementById('src-btn2').addEventListener('click', openSources);
document.getElementById('src-close').addEventListener('click', () => dlg.close());
dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
dlg.addEventListener('close', () => { if (dlg._opener) dlg._opener.focus(); });

// ----- connection banner -----
const banner = document.getElementById('banner');
let down = false, recoverTimer;
function showDown() {
  down = true;
  replace(banner, h('span', null, 'The model server is not responding. Your inputs are kept; results cannot be computed until it is back.'),
    h('button', { type: 'button', class: 'btn btn-sm', onclick: recover }, 'Check again'));
  banner.hidden = false;
  clearTimeout(recoverTimer); recoverTimer = setTimeout(recover, 6000);
}
async function recover() {
  clearTimeout(recoverTimer);
  try { await loadHealth(); await boot(true); }
  catch { if (down) recoverTimer = setTimeout(recover, 6000); }
}
onConnection((up) => {
  if (!up && !down) showDown();
  if (up && down) { down = false; banner.hidden = true; announce('Server connection restored'); }
});

// ----- footer status -----
on('health', (hl) => {
  document.getElementById('foot-status').textContent = `WIOD ${hl.wiod.year} loaded · WITS ${hl.wits.done}/${hl.wits.total} · ${hl.ports.count.toLocaleString('en-US')} ports`;
});

// ----- router -----
function parse() {
  const m = /^#\/([a-z]+)(?:\/([a-z]+))?(?:\?(.*))?$/.exec(location.hash);
  return { name: m && ROUTES[m[1]] ? m[1] : 'model', sub: m && m[2], query: new URLSearchParams((m && m[3]) || '') };
}
function route() {
  const { name, sub, query } = parse();
  if (!S.meta) return;
  if (current && current !== name && views[current] && views[current].inst.onHide) views[current].inst.onHide();
  Object.entries(views).forEach(([k, v]) => { v.el.hidden = k !== name; });
  if (!views[name]) {
    const el = document.getElementById(`view-${name}`);
    const inst = ROUTES[name].mount(el, {}) || {};
    views[name] = { el, inst };
  }
  const v = views[name];
  v.el.hidden = false;
  current = name;
  document.querySelectorAll('#nav a').forEach((a) => { const on_ = a.dataset.route === name; a.classList.toggle('on', on_); if (on_) { a.setAttribute('aria-current', 'page'); { const nv = a.parentElement; if (nv.scrollWidth > nv.clientWidth) nv.scrollLeft = a.offsetLeft - (nv.clientWidth - a.offsetWidth) / 2; } } else a.removeAttribute('aria-current'); });
  document.title = `${ROUTES[name].title} · Supply Chain Digital Twin`;
  if (v.inst.onShow) v.inst.onShow(sub, query);
  if (!first) { const hd = v.el.querySelector('.view-h'); if (hd) hd.focus({ preventScroll: true }); window.scrollTo(0, 0); announce(ROUTES[name].title); }
  first = false;
}
window.addEventListener('hashchange', route);

on('open-scenario', (sc) => {
  // Mount and show the model view now: hashchange fires later, after this handler.
  if (location.hash !== '#/model') location.hash = '#/model';
  route();
  views.model.inst.openScenario(sc);
});

// ----- boot -----
let booted = false;
async function boot(again) {
  const main = document.getElementById('main');
  try {
    await Promise.all([loadMeta(true), loadHealth(), get('/api/settings').then((x) => { S.settings = x; })]);
  } catch (e) {
    if (!booted) {
      Object.values(views).forEach((v) => { v.el.hidden = true; });
      let box = document.getElementById('boot-err');
      if (!box) { box = h('section', { id: 'boot-err', class: 'view' }); main.prepend(box); }
      replace(box, h('div', { class: 'state-err', role: 'alert' }, h('h1', { class: 'panel-title' }, 'The model server is not responding'), h('p', null, explain(e)),
        h('p', { class: 'small' }, 'Start it from the project folder with ./run.sh, then try again.'), h('button', { type: 'button', class: 'btn btn-primary', onclick: () => boot() }, 'Try again')));
    }
    return;
  }
  const box = document.getElementById('boot-err'); if (box) box.remove();
  if (!booted) { booted = true; route(); }
  else if (again) { // reconnect: refresh the current view's data
    const v = views[current]; if (v && v.inst.onShow) v.inst.onShow(parse().sub);
    if (v && v.inst.retryMeta && !S.result) v.inst.retryMeta();
  }
}
boot();
