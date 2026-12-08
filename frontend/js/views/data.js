import { h, clear, replace, announce, toast } from '../dom.js';
import { get, post, explain, ApiError } from '../api.js';
import { S, loadHealth, cname } from '../state.js';
import { chip } from '../ui/num.js';
import { tabs } from '../ui/tabs.js';
import { dataTable } from '../ui/table.js';
import { dec, int, money, date } from '../fmt.js';

const sci = (v) => { const [m, e] = v.toExponential(1).split('e'); return `${m} × 10${String(Number(e)).replace('-', '⁻').replace(/\d/g, (d) => '⁰¹²³⁴⁵⁶⁷⁸⁹'[d])}`; };

const MISSING = [
  ['No firm-level links', 'The model knows sectors inside economies, not companies. Who buys from whom at firm level is commercial data and is not in the app, so a single plant or supplier cannot be shocked.'],
  ['No live shipping', 'Port figures are a cached snapshot from IMF PortWatch with the date shown, not live vessel positions or congestion. A closure is a share of a country’s maritime trade scaled by days, not a reading of actual traffic.'],
  ['A fixed 2014 structure', 'The input-output table is for 2014. Supply chains have moved since: new suppliers, new rules, new products. Reported trade from WITS is available for more recent years, but the shock model does not use it.'],
  ['No prices, stockpiles or substitution', 'A loss is a quantity of output removed. Buyers do not find other suppliers, draw down inventories, raise prices or reroute through other ports, and nothing recovers over time. Real shocks usually move less than a model with no adjustment says; some move more.'],
  ['Chokepoints are unavailable', 'Straits and canals appear in the PortWatch data, but it gives no country exposure for them: it does not say which economy’s trade passes through. Without that, a closure cannot be turned into a shock on the model’s economies, so the shock builder does not offer them.'],
  ['Ports outside the 43 economies', 'A port in a country the table does not model separately sits inside the Rest of world aggregate. It is listed but cannot be chosen. Rest of world is also drawn as a tile, not a place, because it is many economies.'],
  ['Downstream effects are an allocation', 'The downstream half uses the Ghosh model, an upper-bound style allocation rather than a forecast. How much of a lost input turns into lost output is the pass-through setting, which is an estimate you can change.'],
];

export function mountData(root) {
  let timer;
  let tb;
  const dash = h('div', { class: 'data-body' });
  root.append(h('h1', { class: 'view-h', tabindex: '-1', id: 'view-data-h' }, 'Data and limits'), dash);

  // ----- ingestion -----
  const ing = h('section', { class: 'dpanel', 'aria-labelledby': 'ing-h' });
  const prog = h('progress', { class: 'prog', max: '1', value: '0', 'aria-label': 'WITS download progress' });
  const progT = h('span', { class: 'prog-t' });
  const ingBody = h('div', null);
  const ingBtn = h('button', { type: 'button', class: 'btn btn-primary', onclick: startIngest }, 'Start download');
  const ingMsg = h('p', { class: 'small', 'aria-live': 'polite' });
  let lastStatus = null;

  function drawIngest(s) {
    lastStatus = s;
    const running = s.status === 'running';
    prog.max = s.total || 1; prog.value = s.done || 0;
    progT.textContent = `${s.done} of ${s.total} economy-years downloaded`;
    ingBtn.disabled = running;
    ingBtn.textContent = running ? 'Downloading…' : s.status === 'done' ? 'Download again' : s.status === 'idle' ? 'Start download' : 'Resume download';
    const statusWord = { idle: 'Not started', running: 'Running', done: 'Complete', partial: 'Partly complete', error: 'Stopped on an error' }[s.status] || s.status;
    const errs = s.errors || [];
    replace(ingBody,
      h('p', { class: 'dp-line' }, h('strong', null, statusWord), s.current ? ` · now fetching ${typeof s.current === 'string' ? s.current.split(' ').map((t, i) => (i === 0 ? cname(t) : t)).join(' ') : `${cname(s.current.reporter)} ${s.current.year}`}` : '', ` · years ${(s.years || []).join(', ')}`),
      prog, progT,
      h('div', { class: 'b-actions row' }, ingBtn, h('span', { class: 'small' }, 'Resumes where it stopped; finished economies are not fetched again. One request a second, about 13 seconds per economy.')),
      ingMsg,
      errs.length ? h('div', null, h('h3', { class: 'sub-h' }, `${errs.length} economy-year${errs.length === 1 ? '' : 's'} could not be fetched`),
        h('ul', { class: 'err-list' }, ...errs.map((e) => h('li', null, h('strong', null, `${cname(e.reporter)} ${e.year}`), ': ', /NoRecordsFound/.test(e.error) ? 'WITS holds no records for this economy and year, so it is skipped. The trade explorer shows the coverage gap.' : e.error)))) : null);
  }

  async function poll() {
    clearTimeout(timer);
    try {
      const s = await get('/api/ingest/status');
      drawIngest(s);
      if (s.status === 'running' && !root.hidden) timer = setTimeout(poll, 2000);
      else if (lastWasRunning) { lastWasRunning = false; loadHealth().catch(() => {}); announce(`WITS download ${s.status}`); loadValidation(); }
      lastWasRunning = s.status === 'running';
    } catch (e) {
      replace(ingBody, h('div', { class: 'state-err', role: 'alert' }, h('p', null, explain(e)), h('button', { type: 'button', class: 'btn btn-primary', onclick: poll }, 'Try again')));
    }
  }
  let lastWasRunning = false;
  async function startIngest() {
    ingBtn.disabled = true; ingMsg.textContent = 'Starting…';
    try {
      await post('/api/ingest/wits', {});
      ingMsg.textContent = '';
      toast('WITS download started'); announce('WITS download started');
      lastWasRunning = true;
      timer = setTimeout(poll, 600);
    } catch (e) { ingMsg.textContent = explain(e); ingBtn.disabled = false; }
  }
  ing.append(h('h2', { id: 'ing-h', class: 'panel-title' }, 'Reported trade download ', chip('historical')),
    h('p', { class: 'intro-p' }, 'Bilateral exports from World Bank WITS feed the trade explorer and the validation check below. They are fetched in the background, one economy at a time. The shock model itself runs on the 2014 table and does not wait for them.'), ingBody);

  // ----- measured checks -----
  const checks = h('section', { class: 'dpanel', 'aria-labelledby': 'chk-h' });
  const resid = h('div', { class: 'check-block' });
  const valid = h('div', { class: 'check-block' });
  checks.append(h('h2', { id: 'chk-h', class: 'panel-title' }, 'Measured checks'),
    h('p', { class: 'intro-p' }, 'Two numbers computed on the loaded data. They test the arithmetic and the table against outside records. Neither tests whether a shock result is right.'), resid, valid);

  function drawResid() {
    const w = S.health && S.health.wiod;
    if (!w) { replace(resid, h('p', null, 'Not loaded.')); return; }
    const r = w.leontief_residual;
    replace(resid, h('h3', { class: 'sub-h' }, 'Leontief residual ', chip(w.label || 'historical')),
      h('p', { class: 'metric' }, h('span', { class: 'metric-v' }, sci(r)), h('span', { class: 'metric-u' }, ` relative error, limit 10⁻⁶, ${int(w.n)} country-sectors`)),
      h('p', { class: 'small' }, h('strong', null, 'Shows: '), `solving x = (I − A)⁻¹ f from the table’s own coefficients and final demand returns the table’s gross output to this accuracy, so the matrix inversion and the loaded data are consistent.`),
      h('p', { class: 'small' }, h('strong', null, 'Does not show: '), 'that the technical coefficients still hold, or that the model matches how the economy responds to a shock. It is a check on arithmetic.'));
  }

  async function loadValidation() {
    replace(valid, h('div', { class: 'loading', role: 'status' }, h('div', { class: 'skel skel-tab' })));
    try {
      const v = await get('/api/validation');
      if (v.status !== 'ok') {
        replace(valid, h('h3', { class: 'sub-h' }, 'WIOD against reported trade'),
          h('div', { class: 'state-empty' }, h('p', null, `Not available yet. ${v.reason || 'The WITS 2014 data has not been downloaded.'}`), h('p', { class: 'small' }, 'Start the download above; the check appears once WITS 2014 is stored.')));
        return;
      }
      const lo = v.ratio_p25, mid = v.median_ratio, hi = v.ratio_p75;
      const lx = d3.scaleLog().domain([0.25, 4]).range([20, 280]);
      const svg = d3.create('svg').attr('viewBox', '0 0 300 44').attr('class', 'ratio-svg').attr('role', 'img').attr('aria-label', `Ratio of WIOD to WITS exports: quartiles ${dec(lo)} to ${dec(hi)}, median ${dec(mid)}; 1 means equal`);
      svg.append('line').attr('x1', 20).attr('x2', 280).attr('y1', 20).attr('y2', 20).attr('class', 'band-axis');
      [0.25, 0.5, 1, 2, 4].forEach((t) => { svg.append('line').attr('x1', lx(t)).attr('x2', lx(t)).attr('y1', 16).attr('y2', 24).attr('class', t === 1 ? 'band-zero' : 'band-cap'); svg.append('text').attr('x', lx(t)).attr('y', 40).attr('text-anchor', 'middle').attr('class', 'band-zero-t').text(t === 1 ? '1 = equal' : t); });
      svg.append('rect').attr('x', lx(lo)).attr('width', lx(hi) - lx(lo)).attr('y', 12).attr('height', 16).attr('class', 'ratio-iqr');
      svg.append('line').attr('x1', lx(mid)).attr('x2', lx(mid)).attr('y1', 8).attr('y2', 32).attr('class', 'band-central');
      replace(valid, h('h3', { class: 'sub-h' }, 'WIOD goods flows against WITS reported exports, 2014 ', chip(v.label || 'historical')),
        h('div', { class: 'metrics' },
          h('div', null, h('span', { class: 'metric-v' }, dec(v.pearson_r_log, 3)), h('span', { class: 'metric-u' }, 'Pearson r on logs')),
          h('div', null, h('span', { class: 'metric-v' }, int(v.n_pairs)), h('span', { class: 'metric-u' }, `country pairs, ${v.n_reporters} reporters`)),
          h('div', null, h('span', { class: 'metric-v' }, dec(v.median_ratio, 2)), h('span', { class: 'metric-u' }, `median WIOD ÷ WITS (middle half ${dec(lo)} to ${dec(hi)})`))),
        h('figure', { class: 'ratio-fig' }, svg.node(), h('figcaption', { class: 'small' }, 'Where the middle half of the pair ratios fall, on a log scale. The bar is the interquartile range; the line is the median.')),
        h('p', { class: 'small' }, h('strong', null, 'Shows: '), `for the same exporter and partner, the table’s goods deliveries track independently reported customs exports closely on a log scale. The table is typically about ${Math.round((1 - mid) * 100)}% lower than reported exports (median ratio ${dec(mid)}); totals are US$ ${money(v.wiod_total_usd_m)} in WIOD against ${money(v.wits_total_usd_m)} in WITS.`),
        h('p', { class: 'small' }, h('strong', null, 'Does not show: '), 'that results for services are right (WITS covers goods only), that 2014 still describes today, or that the sizes agree: a correlation of logs ignores a constant factor. ', `Single pairs can differ by a factor of 100 or more; the largest gaps involve ${[...new Set(v.largest_log_gaps.slice(0, 5).flatMap((g) => [g.reporter, g.partner]))].map(cname).join(', ')}.`),
        h('details', { class: 'detail' }, h('summary', null, 'Scope, caveats and the largest gaps'),
          h('dl', { class: 'dl' }, h('dt', null, 'WIOD side'), h('dd', null, v.scope.wiod), h('dt', null, 'WITS side'), h('dd', null, v.scope.wits), h('dt', null, 'Why they match'), h('dd', null, v.scope.why), h('dt', null, 'Pairs'), h('dd', null, v.scope.pairs)),
          h('ul', { class: 'err-list' }, ...(v.caveats || []).map((c) => h('li', null, c))),
          dataTable({ caption: 'Largest log gaps between WIOD and WITS', rows: v.largest_log_gaps, sort: { key: 'gap', dir: 'desc' },
            columns: [
              { key: 'p', label: 'Exporter to partner', sticky: true, value: (r) => `${r.reporter}${r.partner}`, render: (r) => `${cname(r.reporter)} → ${cname(r.partner)}` },
              { key: 'w', label: 'WIOD, US$ mn', num: true, value: (r) => r.wiod, render: (r) => dec(r.wiod, 1) },
              { key: 't', label: 'WITS, US$ mn', num: true, value: (r) => r.wits, render: (r) => dec(r.wits, 1) },
              { key: 'gap', label: 'WITS ÷ WIOD', num: true, value: (r) => r.wits / Math.max(r.wiod, 1e-9), render: (r) => `${dec(r.wits / Math.max(r.wiod, 1e-9), 0)}×` },
            ] }).el));
    } catch (e) {
      replace(valid, h('div', { class: 'state-err', role: 'alert' }, h('p', null, explain(e)), h('button', { type: 'button', class: 'btn btn-primary', onclick: loadValidation }, 'Try again')));
    }
  }

  const status = h('div', null, ing, checks);
  const limits = h('section', { class: 'dpanel', 'aria-labelledby': 'lim-h' },
    h('h2', { id: 'lim-h', class: 'panel-title' }, 'What is missing'),
    h('p', { class: 'intro-p' }, 'Read results with these gaps in mind. None of them is a bug; each is a choice about what public data can support.'),
    h('dl', { class: 'miss' }, ...MISSING.flatMap(([t, d]) => [h('dt', null, t), h('dd', null, d)])),
    h('p', { class: 'small' }, 'The model is educational. It is not a forecast and should not be used for trading, insurance or policy decisions.'));

  tb = tabs([{ key: 'status', label: 'Data status', build: () => status }, { key: 'limits', label: 'What is missing', build: () => limits }], { label: 'Data and limits' });
  dash.append(tb.el);

  return {
    onShow(sub) {
      tb.select(sub === 'limits' ? 1 : 0);
      drawResid(); poll(); loadValidation();
      loadHealth().then(drawResid).catch(() => {});
    },
    onHide() { clearTimeout(timer); },
  };
}
