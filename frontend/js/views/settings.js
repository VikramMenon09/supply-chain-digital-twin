import { h, clear, replace, nextId, announce, toast } from '../dom.js';
import { get, put, explain, ApiError } from '../api.js';
import { S } from '../state.js';
import { chip } from '../ui/num.js';

const DEFAULTS = { phi_low: 0.25, phi_central: 0.5, phi_high: 1.0, maritime_share: 0.8 };
const FIELDS = [
  { key: 'phi_low', label: 'Pass-through, low', help: 'Share of lost inputs that cut a buyer’s output in the mild case. Sets the mild end of the band.' },
  { key: 'phi_central', label: 'Pass-through, central', help: 'The central case. Sits between low and high.' },
  { key: 'phi_high', label: 'Pass-through, high', help: 'Full pass-through: every lost input cuts output one for one in the Ghosh allocation. Sets the severe end of the band.' },
  { key: 'maritime_share', label: 'Maritime share of goods trade', help: 'Share of a country’s goods trade that moves by sea, used to scale a port closure. The band varies it by ±0.1.' },
];

export function mountSettings(root) {
  const id = nextId('set');
  let saved = null;
  const inputs = {};
  const errs = {};
  const formErr = h('div', { class: 'form-err', role: 'alert', hidden: true });
  const status = h('p', { class: 'set-status', 'aria-live': 'polite' });
  const track = h('div', { class: 'phi-track', role: 'img', 'aria-label': 'Pass-through settings on a scale from 0 to 1' });
  const saveBtn = h('button', { type: 'submit', class: 'btn btn-primary' }, 'Save settings');
  const resetBtn = h('button', { type: 'button', class: 'btn', onclick: () => { FIELDS.forEach((f) => { inputs[f.key].value = String(DEFAULTS[f.key]); }); drawTrack(); clearErrors(); status.textContent = 'Defaults filled in. Save to apply them.'; } }, 'Fill in the defaults');
  const body = h('div', { class: 'set-body' });

  root.append(h('h1', { class: 'view-h', tabindex: '-1', id: 'view-settings-h' }, 'Settings'), body);

  function drawTrack() {
    clear(track);
    track.append(h('span', { class: 'phi-line' }));
    [['phi_low', 'low'], ['phi_central', 'central'], ['phi_high', 'high']].forEach(([k, l]) => {
      const v = Number(inputs[k].value);
      if (Number.isFinite(v) && v >= 0 && v <= 1) track.append(h('span', { class: 'phi-tick', style: `left:${v * 100}%` }, h('i'), h('b', null, l)));
    });
    track.append(h('span', { class: 'phi-end l' }, '0'), h('span', { class: 'phi-end r' }, '1'));
    track.setAttribute('aria-label', `Pass-through: low ${inputs.phi_low.value}, central ${inputs.phi_central.value}, high ${inputs.phi_high.value}`);
  }

  function clearErrors() {
    formErr.hidden = true;
    Object.values(errs).forEach((e) => { e.hidden = true; e.textContent = ''; });
    Object.values(inputs).forEach((i) => i.removeAttribute('aria-invalid'));
  }
  function fieldError(k, m) { errs[k].textContent = m; errs[k].hidden = false; inputs[k].setAttribute('aria-invalid', 'true'); }

  function build(vals) {
    saved = vals;
    const fields = FIELDS.map((f) => {
      const inp = h('input', { class: 'input num-in', id: `${id}-${f.key}`, type: 'text', inputmode: 'decimal', autocomplete: 'off', value: String(vals[f.key]), 'aria-describedby': `${id}-${f.key}-h ${id}-${f.key}-e`, oninput: () => { drawTrack(); } });
      const err = h('div', { class: 'err', id: `${id}-${f.key}-e`, hidden: true });
      inputs[f.key] = inp; errs[f.key] = err;
      return h('div', { class: 'field' }, h('label', { class: 'lab', for: inp.id }, f.label), inp,
        h('div', { class: 'help', id: `${id}-${f.key}-h` }, f.help, ' ', h('span', { class: 'muted' }, `Default ${DEFAULTS[f.key]}.`)), err);
    });
    const form = h('form', { class: 'set-form', novalidate: true, 'aria-labelledby': `${id}-h` },
      h('h2', { id: `${id}-h`, class: 'panel-title' }, 'Estimated parameters ', chip('estimated')),
      h('p', { class: 'intro-p' }, 'These four numbers are assumptions, not measurements. No dataset pins them down, so they are estimates you can change. They set how far the downstream loss spreads and how much of a country’s trade a port carries; they do not change the 2014 table or the port shares.'),
      h('div', { class: 'phi-wrap' }, h('h3', { class: 'sub-h' }, 'Pass-through on the 0 to 1 scale'), track),
      h('div', { class: 'set-grid' }, fields), formErr,
      h('div', { class: 'b-actions row' }, saveBtn, resetBtn), status);
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault(); clearErrors(); status.textContent = '';
      const payload = {}; let bad = false;
      FIELDS.forEach((f) => {
        const t = inputs[f.key].value.trim();
        const n = Number(t);
        if (t === '' || !Number.isFinite(n)) { fieldError(f.key, t === '' ? 'Enter a number between 0 and 1.' : 'That is not a number. Use a decimal such as 0.5.'); bad = true; }
        payload[f.key] = n;
      });
      if (bad) { form.querySelector('[aria-invalid="true"]').focus(); return; }
      saveBtn.disabled = true; saveBtn.textContent = 'Saving…';
      try {
        const res = await put('/api/settings', payload);
        S.settings = res; saved = res;
        FIELDS.forEach((f) => { inputs[f.key].value = String(res[f.key]); }); drawTrack();
        status.textContent = 'Saved. New shocks use these values. A scenario you already saved keeps the result it was saved with until you open and save it again.';
        toast('Settings saved'); announce('Settings saved');
      } catch (e) {
        if (e instanceof ApiError && e.kind === 'invalid') {
          const m = /^(\w+): (.*)$/.exec(e.message);
          if (m && inputs[m[1]]) { fieldError(m[1], m[2]); inputs[m[1]].focus(); }
          else { formErr.textContent = e.message.replace(/^body: (Value error, )?/, ''); formErr.hidden = false; announce(formErr.textContent); }
        } else { formErr.textContent = explain(e); formErr.hidden = false; }
      } finally { saveBtn.disabled = false; saveBtn.textContent = 'Save settings'; }
    });
    replace(body, form);
    drawTrack();
  }

  async function load() {
    replace(body, h('div', { class: 'loading', role: 'status' }, h('div', { class: 'skel skel-tab' })));
    try { S.settings = await get('/api/settings'); build(S.settings); }
    catch (e) { replace(body, h('div', { class: 'state-err', role: 'alert' }, h('h2', { class: 'panel-title' }, 'Could not load settings'), h('p', null, explain(e)), h('button', { type: 'button', class: 'btn btn-primary', onclick: load }, 'Try again'))); }
  }
  return { onShow() { if (!saved) load(); } };
}
