import { h, nextId, clear, announce } from '../dom.js';
import { get } from '../api.js';
import { S, cname, describe, TYPE_NAME } from '../state.js';
import { combobox } from '../ui/combobox.js';
import { checklist } from '../ui/checklist.js';

const TYPE_HELP = {
  demand_drop: 'Final demand in one economy falls. The model traces which suppliers, at home and abroad, lose output.',
  export_ban: 'One economy stops selling chosen sectors to chosen partners. Hits its own supply chains and, as an estimate, the buyers downstream.',
  port_closure: 'A real port closes for some days. Its share of the country’s sea-borne trade is removed from goods trade in and out.',
};

/** Builds the shock form. cb: { onRun(spec), busy() } */
export function createBuilder(cb) {
  const form = {
    type: 'demand_drop',
    demand_drop: { country: null, sectorMode: 'all', sectors: new Set(), pct: '' },
    export_ban: { exporter: null, sectorMode: 'pick', sectors: new Set(['C26']), destMode: 'all', dests: new Set(), pct: '' },
    port_closure: { port: null, days: '30', direction: 'both' },
  };
  const fields = h('div', { class: 'b-fields' });
  const words = h('p', { class: 'b-words', 'aria-live': 'polite' });
  const formErr = h('div', { class: 'form-err', role: 'alert', hidden: true });
  const runBtn = h('button', { type: 'submit', class: 'btn btn-primary btn-run' }, 'Run shock');
  const root = h('form', { class: 'builder', novalidate: true, 'aria-labelledby': 'b-title' });
  const refs = {}; // live refs for validation

  const modelCountries = () => S.meta.countries.filter((c) => c.in_model);
  const goodsItems = () => S.meta.sectors.map((s) => ({ value: s.code, label: s.name.trim(), tag: s.is_goods ? 'goods' : null }));
  const sectorQuick = [
    { label: 'Goods only', pick: (i) => S.bySector[i.value].is_goods },
    { label: 'Services only', pick: (i) => !S.bySector[i.value].is_goods },
    { label: 'All', pick: () => true },
  ];

  function countryBox(label, key, help) {
    const f = form[form.type];
    const cb2 = combobox({
      label, help, placeholder: 'Type a country name or code', emptyText: 'No economy matches that.',
      getOptions: (q) => {
        const t = q.toLowerCase();
        const inM = modelCountries().filter((c) => !t || `${c.name} ${c.iso3}`.toLowerCase().includes(t))
          .map((c) => ({ value: c.iso3, label: c.name, sub: c.iso3 }));
        const out = t.length >= 2 ? S.meta.countries.filter((c) => !c.in_model && `${c.name} ${c.iso3}`.toLowerCase().includes(t)).slice(0, 6)
          .map((c) => ({ value: c.iso3, label: c.name, sub: c.iso3, disabled: true, reason: 'Inside Rest of world; not modelled alone' })) : [];
        return [...inM, ...out];
      },
      onSelect: (o) => { f[key] = o ? o.value : null; update(); },
    });
    if (f[key]) cb2.setValue({ value: f[key], label: cname(f[key]), sub: f[key] });
    return cb2;
  }

  function numberField({ id, label, unit, help, value, onInput, inputmode = 'decimal' }) {
    const inp = h('input', {
      id, class: 'input num-in', type: 'text', inputmode, autocomplete: 'off', value,
      'aria-describedby': `${id}-help ${id}-err`, oninput: (e) => { onInput(e.target.value); err.hidden = true; inp.removeAttribute('aria-invalid'); },
    });
    const err = h('div', { class: 'err', id: `${id}-err`, hidden: true });
    const el = h('div', { class: 'field' }, h('label', { for: id, class: 'lab' }, label),
      h('div', { class: 'with-unit' }, inp, h('span', { class: 'unit' }, unit)),
      h('div', { class: 'help', id: `${id}-help` }, help), err);
    return { el, inp, setError(m) { err.textContent = m; err.hidden = !m; m ? inp.setAttribute('aria-invalid', 'true') : inp.removeAttribute('aria-invalid'); } };
  }

  function sectorSection(f, label) {
    const modeName = nextId('sm');
    const cl = checklist({
      legend: label, items: goodsItems(), quick: sectorQuick, initial: f.sectors, searchPlaceholder: 'Filter 56 sectors…',
      onChange: (s) => { f.sectors = s; update(); },
    });
    const wrap = h('div', { class: 'cl-wrap', hidden: f.sectorMode === 'all' }, cl.el);
    const err = h('div', { class: 'err', hidden: true });
    const radio = (val, text) => h('label', { class: 'radio' }, h('input', {
      type: 'radio', name: modeName, value: val, checked: f.sectorMode === val ? true : null,
      onchange: () => { f.sectorMode = val; wrap.hidden = val === 'all'; update(); },
    }), h('span', null, text));
    const el = h('fieldset', { class: 'field fs' }, h('legend', { class: 'lab' }, 'Sectors'),
      h('div', { class: 'radios' }, radio('all', 'All 56 sectors'), radio('pick', 'Choose sectors')),
      h('div', { class: 'help' }, '23 sectors are goods (agriculture, mining, manufacturing); 33 are services and utilities. Sector codes follow the WIOD classification.'),
      wrap, err);
    return { el, setError: (m) => { err.textContent = m; err.hidden = !m; } };
  }

  function destSection(f) {
    const modeName = nextId('dm');
    const cl = checklist({
      legend: 'Destinations', items: modelCountries().map((c) => ({ value: c.iso3, label: c.name })),
      initial: f.dests, searchPlaceholder: 'Filter economies…', quick: [],
      onChange: (s) => { f.dests = s; update(); },
    });
    const wrap = h('div', { class: 'cl-wrap', hidden: f.destMode === 'all' }, cl.el);
    const err = h('div', { class: 'err', hidden: true });
    const radio = (val, text) => h('label', { class: 'radio' }, h('input', {
      type: 'radio', name: modeName, value: val, checked: f.destMode === val ? true : null,
      onchange: () => { f.destMode = val; wrap.hidden = val === 'all'; update(); },
    }), h('span', null, text));
    const el = h('fieldset', { class: 'field fs' }, h('legend', { class: 'lab' }, 'Sell less to'),
      h('div', { class: 'radios' }, radio('all', 'Every partner'), radio('pick', 'Chosen partners only')),
      wrap, err);
    return { el, setError: (m) => { err.textContent = m; err.hidden = !m; } };
  }

  function portSection(f) {
    const detail = h('div', { class: 'port-detail', 'aria-live': 'polite' });
    const showDetail = () => {
      clear(detail);
      const p = f.port;
      if (!p || !p.country || p.share_export == null || p.share_import == null) return; // port data not loaded yet
      detail.append(h('strong', null, p.label), ` in ${p.country}. Handles ${p.share_export}% of the country\u2019s maritime exports and ${p.share_import}% of its imports${p.vessel_count ? `; ${p.vessel_count.toLocaleString('en-US')} vessel calls` : ''}. `, h('span', { class: 'muted' }, 'Source: IMF PortWatch (cached).'));
    };
    const box = combobox({
      label: 'Port', placeholder: 'Search 2,071 ports by name or country', emptyText: 'No port matches that search.',
      help: 'Ports in countries outside the 43 modelled economies are listed but cannot be chosen.',
      debounceMs: 220,
      getOptions: async (q) => {
        const list = await get(`/api/ports?q=${encodeURIComponent(q)}&limit=25`);
        return list.map((p) => ({
          value: p.id, label: p.name, ...p,
          sub: `${p.country} · ${p.share_export}% of exports · ${p.share_import}% of imports`,
          disabled: !p.in_model,
          reason: !p.in_model ? `${p.country} is inside the Rest of world aggregate, so this port cannot be simulated` : null,
        }));
      },
      onSelect: (o) => { f.port = o; showDetail(); update(); },
    });
    if (f.port) { box.setValue(f.port); showDetail(); }
    const days = numberField({
      id: nextId('days'), label: 'Closure length', unit: 'days', value: f.days, inputmode: 'decimal',
      help: 'More than 0, up to 365. Scales the port’s share of maritime trade by days ÷ 365.',
      onInput: (v) => { f.days = v; update(); },
    });
    refs.days = days;
    const dn = nextId('dir');
    const dirOpt = (val, text) => h('label', { class: 'radio' }, h('input', {
      type: 'radio', name: dn, value: val, checked: f.direction === val ? true : null, onchange: () => { f.direction = val; update(); },
    }), h('span', null, text));
    const dir = h('fieldset', { class: 'field fs' }, h('legend', { class: 'lab' }, 'Trade blocked'),
      h('div', { class: 'radios' }, dirOpt('both', 'Imports and exports'), dirOpt('imports', 'Imports only'), dirOpt('exports', 'Exports only')),
      h('div', { class: 'help' }, 'Goods sectors only. No rerouting through other ports is assumed.'));
    refs.port = box;
    return h('div', null, box.el, detail, days.el, dir);
  }

  function pctField(f, help) {
    const p = numberField({
      id: nextId('pct'), label: 'Size of the cut', unit: '%', value: f.pct, help,
      onInput: (v) => { f.pct = v; update(); },
    });
    refs.pct = p;
    return p.el;
  }

  function draw() {
    clear(fields);
    for (const k of Object.keys(refs)) delete refs[k];
    const f = form[form.type];
    fields.append(h('p', { class: 'b-type-help' }, TYPE_HELP[form.type]));
    if (form.type === 'demand_drop') {
      refs.country = countryBox('Economy whose demand falls', 'country', 'Only the 43 modelled economies and the Rest of world aggregate can be shocked.');
      refs.sectors = sectorSection(f, 'Sectors');
      fields.append(refs.country.el, refs.sectors.el, pctField(f, 'Share of final demand removed. 10 means a 10% fall. Above 0, up to 100.'));
    } else if (form.type === 'export_ban') {
      refs.exporter = countryBox('Exporting economy', 'exporter', 'The economy that stops selling.');
      refs.sectors = sectorSection(f, 'Sectors');
      refs.dests = destSection(f);
      fields.append(refs.exporter.el, refs.sectors.el, refs.dests.el, pctField(f, 'Share of those deliveries removed. 100 is a full ban. Above 0, up to 100.'));
    } else {
      fields.append(portSection(f));
    }
    update();
  }

  // Parse and validate; returns {spec, errors}
  function collect(showErrors) {
    const f = form[form.type];
    const errors = {};
    let params;
    const pctV = () => {
      const t = String(f.pct).trim().replace(/%$/, '');
      if (t === '') return errors.pct = 'Enter a percentage, for example 10.';
      const n = Number(t);
      if (!Number.isFinite(n)) return errors.pct = 'That is not a number. Use digits, for example 12.5.';
      if (n <= 0) return errors.pct = 'Must be above 0. A 0% change does nothing.';
      if (n > 100) return errors.pct = 'Cannot exceed 100. This is a percentage of the flow, so 100 removes all of it.';
      return n / 100;
    };
    if (form.type === 'demand_drop') {
      if (!f.country) errors.country = 'Choose an economy from the list.';
      if (f.sectorMode === 'pick' && !f.sectors.size) errors.sectors = 'Tick at least one sector, or switch to All sectors.';
      const pc = pctV();
      params = { country: f.country, sectors: f.sectorMode === 'all' ? 'all' : [...f.sectors], pct: pc };
    } else if (form.type === 'export_ban') {
      if (!f.exporter) errors.exporter = 'Choose an exporting economy from the list.';
      if (f.sectorMode === 'pick' && !f.sectors.size) errors.sectors = 'Tick at least one sector, or switch to All sectors.';
      if (f.destMode === 'pick') {
        if (!f.dests.size) errors.dests = 'Tick at least one partner, or switch to Every partner.';
        else if (f.exporter && f.dests.size === 1 && f.dests.has(f.exporter)) errors.dests = 'An economy cannot cut exports to itself. Choose another partner.';
      }
      const pc = pctV();
      params = { exporter: f.exporter, sectors: f.sectorMode === 'all' ? 'all' : [...f.sectors], destinations: f.destMode === 'all' ? 'all' : [...f.dests], pct: pc };
    } else {
      if (!f.port) errors.port = 'Search and choose a port from the list.';
      const t = String(f.days).trim();
      const n = Number(t);
      if (t === '') errors.days = 'Enter a number of days, for example 30.';
      else if (!Number.isFinite(n)) errors.days = 'That is not a number. Use digits, for example 30.';
      else if (n <= 0) errors.days = 'Must be more than 0 days.';
      else if (n > 365) errors.days = 'Cannot exceed 365 days. The model scales by days ÷ 365.';
      params = { port_id: f.port && f.port.value, days: n, direction: f.direction };
    }
    if (showErrors) {
      refs.country && refs.country.setError(errors.country || '');
      refs.exporter && refs.exporter.setError(errors.exporter || '');
      refs.sectors && refs.sectors.setError(errors.sectors || '');
      refs.dests && refs.dests.setError(errors.dests || '');
      refs.port && refs.port.setError(errors.port || '');
      refs.pct && refs.pct.setError(errors.pct || '');
      refs.days && refs.days.setError(errors.days || '');
    }
    return { spec: { type: form.type, params }, errors };
  }

  function update() {
    formErr.hidden = true;
    const { spec, errors } = collect(false);
    const ok = !Object.keys(errors).length;
    words.textContent = ok ? describe(spec.type, spec.params, form.type === 'port_closure' && form.port_closure.port ? { port: form.port_closure.port.label } : null) : 'Fill in the fields above to see the shock described in words.';
    words.classList.toggle('ready', ok);
    if (cb.onEdit) cb.onEdit(spec);
  }

  root.addEventListener('submit', (ev) => {
    ev.preventDefault();
    if (cb.busy()) return;
    const { spec, errors } = collect(true);
    const keys = Object.keys(errors);
    if (keys.length) {
      announce(`${keys.length} field${keys.length === 1 ? '' : 's'} need attention: ${Object.values(errors).join(' ')}`);
      const first = root.querySelector('[aria-invalid="true"], .err:not([hidden])');
      const target = first && (first.matches('input') ? first : first.closest('.field')?.querySelector('input'));
      if (target) target.focus();
      return;
    }
    if (form.type === 'port_closure') spec.params.port_name = form.port_closure.port.label;
    cb.onRun(spec);
  });

  const typeId = nextId('type');
  const typeRow = h('fieldset', { class: 'seg', 'aria-label': 'Shock type' }, h('legend', { class: 'sr' }, 'Shock type'),
    ...['demand_drop', 'export_ban', 'port_closure'].map((t) => h('label', { class: 'seg-opt' }, h('input', {
      type: 'radio', name: typeId, value: t, checked: form.type === t ? true : null,
      onchange: () => { form.type = t; draw(); },
    }), h('span', null, TYPE_NAME[t]))));

  root.append(
    h('h2', { id: 'b-title', class: 'panel-title' }, 'Build a shock'),
    typeRow, fields, words, formErr,
    h('div', { class: 'b-actions' }, runBtn));

  draw();

  return {
    el: root,
    setBusy(b) { runBtn.disabled = b; runBtn.textContent = b ? 'Running…' : 'Run shock'; root.setAttribute('aria-busy', String(b)); },
    showError(msg) {
      const m = /^params\.(pct|days): (.*)$/.exec(msg || '');
      if (m && refs[m[1]]) { refs[m[1]].setError(m[2]); refs[m[1]].inp.focus(); formErr.hidden = true; return; }
      formErr.textContent = msg; formErr.hidden = !msg;
    },
    // Populate the form from a spec and re-draw. port: {id, name, iso3, country, share_*, vessel_count}
    load(spec, port) {
      form.type = spec.type;
      const p = spec.params;
      if (spec.type === 'demand_drop') {
        Object.assign(form.demand_drop, { country: p.country, sectorMode: p.sectors === 'all' ? 'all' : 'pick', sectors: new Set(p.sectors === 'all' ? [] : p.sectors), pct: String(+(p.pct * 100).toFixed(6)) });
      } else if (spec.type === 'export_ban') {
        Object.assign(form.export_ban, {
          exporter: p.exporter, sectorMode: p.sectors === 'all' ? 'all' : 'pick', sectors: new Set(p.sectors === 'all' ? [] : p.sectors),
          destMode: p.destinations === 'all' ? 'all' : 'pick', dests: new Set(p.destinations === 'all' ? [] : p.destinations), pct: String(+(p.pct * 100).toFixed(6)),
        });
      } else {
        form.port_closure.days = String(p.days); form.port_closure.direction = p.direction;
        form.port_closure.port = port ? { value: port.id, label: port.name, ...port } : { value: p.port_id, label: p.port_name || p.port_id, country: '', share_export: '?', share_import: '?', vessel_count: 0 };
      }
      [...typeRow.querySelectorAll('input')].forEach((i) => { i.checked = i.value === form.type; });
      draw();
    },
    validate: () => collect(true),
  };
}
