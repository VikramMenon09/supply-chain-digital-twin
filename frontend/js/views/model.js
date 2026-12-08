import { h, clear, replace, announce, toast } from '../dom.js';
import { get, post, explain, ApiError } from '../api.js';
import { S, emit, on, describe, cname } from '../state.js';
import { chip } from '../ui/num.js';
import { date, int } from '../fmt.js';
import { createBuilder } from './builder.js';
import { renderResult } from './result.js';

const STARTERS = [
  { title: 'China demand falls 10%', note: 'Every sector. A broad demand shock in the world’s largest goods exporter.',
    spec: { type: 'demand_drop', params: { country: 'CHN', sectors: 'all', pct: 0.1 } } },
  { title: 'Taiwan halves its electronics exports', note: 'Computer, electronic and optical products (C26), to every partner.',
    spec: { type: 'export_ban', params: { exporter: 'TWN', sectors: ['C26'], destinations: 'all', pct: 0.5 } } },
  { title: 'Rotterdam closes for 30 days', note: 'Imports and exports. Uses the port’s real share of Dutch sea-borne trade.',
    spec: { type: 'port_closure', params: { port_id: 'port1114', port_name: 'Rotterdam', days: 30, direction: 'both' } } },
];

// port_name is display-only; the API refuses unknown params
const wire = (p) => { const { port_name, ...rest } = p; return rest; };

export function mountModel(root) {
  let seq = 0;
  let busy = false;
  let shownKey = null; // what the result on screen was run with; null while no result is shown
  const specKey = (spec) => JSON.stringify([spec.type, Object.entries(wire(spec.params)).sort().map(([k, v]) => [k, Array.isArray(v) ? [...v].sort() : v])]);
  // The form and the result can drift apart (another shock type, an edited field). Say so on the result instead of
  // letting it pass for the answer to the form.
  const priorNote = h('p', { class: 'prior-note', role: 'status', hidden: true },
    h('strong', null, 'Previous run. '), 'The form has changed since. Press Run shock to run what it now describes.');
  const builder = createBuilder({
    onRun: (spec) => run(spec), busy: () => busy,
    onEdit: (spec) => { if (shownKey) priorNote.hidden = specKey(spec) === shownKey; },
  });
  const stage = h('div', { class: 'stage', 'aria-live': 'off' });
  const stageWrap = h('div', { class: 'stage-wrap' }, stage);

  root.append(
    h('h1', { class: 'view-h', tabindex: '-1', id: 'view-model-h' }, 'Shock model'),
    h('div', { class: 'model-grid' }, h('div', { class: 'b-col' }, builder.el), stageWrap));

  function intro() {
    shownKey = null;
    const src = (S.meta.sources || []);
    const list = h('ul', { class: 'src-mini' }, ...src.map((s) => h('li', null, chip(s.label, s.label), h('span', null, s.name,
      s.label === 'cached' ? ` (retrieved ${date(s.retrieved)})` : ''))));
    replace(stage, h('section', { class: 'intro', 'aria-labelledby': 'intro-h' },
      h('h2', { id: 'intro-h', class: 'intro-h' }, 'See how a disruption spreads through world trade'),
      h('p', { class: 'intro-p' }, `This model holds 44 economies and 56 sectors as a network, built from the 2014 WIOD input-output table, with World Bank WITS bilateral trade and IMF PortWatch port data alongside. Pick a shock and it shows which economies and sectors lose output and value added, how wide the uncertainty is, and what was assumed.`),
      h('p', { class: 'intro-p strong' }, 'It is an educational model, not a forecast. Treat results as first-order estimates under stated assumptions.'),
      h('h3', { class: 'sub-h' }, 'Start with an example'),
      h('ul', { class: 'starters' }, ...STARTERS.map((s) => h('li', null, h('button', { type: 'button', class: 'starter', onclick: () => startFrom(s.spec) },
        h('span', { class: 'st-t' }, s.title), h('span', { class: 'st-n' }, s.note), h('span', { class: 'st-go', 'aria-hidden': 'true' }, 'Run →'))))),
      h('p', { class: 'intro-p small' }, 'Or build your own on the left. Each run takes well under a second.'),
      h('h3', { class: 'sub-h' }, 'What it runs on'),
      list,
      h('p', { class: 'intro-p small' }, 'Not in the model: firm-level links, live shipping, prices and substitution, or any structure after 2014. ', h('a', { href: '#/data' }, 'Read what is missing'), '.')));
  }

  function loading(spec) {
    replace(stage, h('div', { class: 'loading', role: 'status' },
      h('p', { class: 'loading-t' }, `Running: ${describe(spec.type, spec.params)}`),
      h('div', { class: 'skel skel-fig' }), h('div', { class: 'skel skel-band' }), h('div', { class: 'skel skel-tab' })));
  }

  function failure(e, spec) {
    const kind = e instanceof ApiError ? e.kind : 'server';
    const title = { down: 'The server is not responding', rate: 'Rate limit reached', invalid: 'The model refused these inputs', missing: 'Something referenced is missing', server: 'The model hit an error' }[kind];
    let wait = e.retryAfter || 0;
    const retry = h('button', { type: 'button', class: 'btn btn-primary', onclick: () => run(spec) }, 'Try again');
    let timer;
    if (kind === 'rate' && wait) {
      retry.disabled = true;
      const tick = () => { retry.textContent = wait > 0 ? `Try again in ${wait} s` : 'Try again'; if (wait <= 0) { retry.disabled = false; clearInterval(timer); } wait--; };
      tick(); timer = setInterval(tick, 1000);
    }
    replace(stage, h('div', { class: 'state-err', role: 'alert' },
      h('h2', { class: 'panel-title', tabindex: '-1', id: 'err-h' }, title), h('p', null, explain(e)),
      kind === 'invalid' ? h('p', { class: 'small' }, 'Adjust the inputs on the left and run again.') : h('div', { class: 'err-actions' }, retry)));
  }

  async function run(spec) {
    if (busy) return;
    busy = true; builder.setBusy(true); builder.showError('');
    shownKey = null;
    const my = ++seq;
    loading(spec);
    announce('Running the shock model');
    try {
      const res = await post('/api/shock', { type: spec.type, params: wire(spec.params) });
      if (my !== seq) return;
      show(res, spec, null);
      announce(`Result ready. World output ${res.summary.d_output < 0 ? 'falls' : 'changes'} by ${res.summary.pct_world_output.toFixed(2)} percent.`);
    } catch (e) {
      if (my !== seq) return;
      if (e instanceof ApiError && e.kind === 'invalid') { builder.showError(e.message); }
      failure(e, spec);
      const h2 = stage.querySelector('#err-h'); if (h2) h2.focus();
    } finally { busy = false; builder.setBusy(false); }
  }

  function show(res, spec, saved) {
    S.result = res; S.spec = spec; S.savedAs = saved;
    shownKey = specKey(spec); priorNote.hidden = true;
    const heading = renderResult(stage, res, spec, {
      saved,
      onSave: async (name) => {
        const s = await post('/api/scenarios', { name, type: spec.type, params: wire(spec.params) });
        S.savedAs = { id: s.id, name: s.name };
        emit('scenarios-changed');
        toast(`Saved scenario “${s.name}”`);
        return s;
      },
    });
    stage.prepend(priorNote);
    if (heading && window.innerWidth < 1000) heading.scrollIntoView({ block: 'start' });
    // Running disables the Run button, which drops keyboard focus to the page; bring it to the result so Tab continues from there.
    const ae = document.activeElement;
    if (heading && (!ae || ae === document.body || root.contains(ae))) heading.focus({ preventScroll: true });
    emit('result', res);
  }

  async function startFrom(spec) {
    builder.load(spec, null);
    run(spec);
    if (spec.type === 'port_closure') {
      try {
        const l = await get(`/api/ports?q=${encodeURIComponent(spec.params.port_name)}&limit=10`);
        const port = l.find((p) => p.id === spec.params.port_id);
        if (port) builder.load(spec, port);
      } catch { /* the form keeps the port id */ }
    }
  }

  intro();

  return {
    onShow(sub, query) {
      if (!S.result && !busy && !stage.firstChild) intro();
      // Shareable link to an example: #/model?example=china|taiwan|rotterdam
      const ex = query && query.get('example');
      const i = ['china', 'taiwan', 'rotterdam'].indexOf(ex);
      if (i >= 0 && !busy) { history.replaceState(null, '', '#/model'); startFrom(STARTERS[i].spec); }
    },
    openScenario(sc) {
      const spec = { type: sc.type, params: { ...sc.params } };
      let port = null;
      const r = sc.result && sc.result.resolved;
      if (sc.type === 'port_closure' && r) {
        port = { id: sc.params.port_id, name: r.port, country: cname(r.iso3), iso3: r.iso3, share_export: r.share_export, share_import: r.share_import, vessel_count: 0, in_model: true };
        spec.params.port_name = r.port;
      }
      builder.load(spec, port);
      show(sc.result, spec, { id: sc.id, name: sc.name });
    },
    retryMeta: intro,
  };
}
