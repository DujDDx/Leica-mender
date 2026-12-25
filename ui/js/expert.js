// Expert mode: sensor map on the left, tabs on the right.  Every change goes into the draft; only a checked draft can be written.
import { h, clear, toast, modal } from './dom.js';
import { t, errText } from './i18n.js';
import { S, act, refresh, render, saveSettings, short } from './app.js';
import { volumePicker, filePicker, confirmTyped, problems, stats, recordText } from './widgets.js';
import { SensorMap, drawPatch } from './sensor.js';

const TABS = ['records', 'checks', 'chip', 'compare', 'write', 'log'];
const E = { tab: 'records', draft: null, map: null, filter: { kind: 'all', source: 'all' }, selected: null, layers: { factory: true, new: true, overlay: true } };

export function renderExpert(main) {
  if (!S.sum.workspace || !S.sum.baseline) {
    main.append(h('section', { class: 'page' }, h('div', { class: 'inner' }, h('h2', {}, t('x.no_camera')), h('p', {}, t('x.no_camera_hint')),
      h('button', { class: 'primary', onclick: () => { S.mode = 'guided'; S.step = 'backup'; render(); } }, t('x.to_backup')))));
    return;
  }
  const coords = h('span', { class: 'mono' }, '');
  const layer = (k) => h('label', {}, h('input', { type: 'checkbox', checked: E.layers[k], onchange: (e) => { E.layers[k] = e.target.checked; E.map && E.map.setLayers(E.layers); } }),
    ' ', h('span', { class: 'dot ' + k }), t('map.' + k));
  const mapbox = h('div', { class: 'mapwrap' });
  const zoom = h('div', { class: 'zoombox' }, h('p', { class: 'muted' }, t('x.click_hint')));
  E.zoom = zoom;
  const side = h('div', { class: 'mapside' }, h('div', { class: 'maptools' }, t('x.sensor'), ' 5268 × 3516', layer('factory'), layer('new'), layer('overlay'), coords), mapbox, zoom);
  const body = h('div', { class: 'tabbody' });
  const tabs = h('div', { class: 'tabs' }, TABS.map((k) => h('button', { class: E.tab === k ? 'on' : '', onclick: () => { E.tab = k; render(); } }, t('tab.' + k))));
  main.append(h('div', { class: 'expert' }, side, h('div', { class: 'tabside' }, tabs, body)));

  (async () => {
    const [dr, pts] = await Promise.all([act('draft'), act('detection_points')]);
    if (!dr) return;
    E.draft = dr;
    E.map = new SensorMap(mapbox, {
      records: dr.records, overlay: pts ? pts.points : [], layers: E.layers,
      onHover: (x, y) => { coords.textContent = x >= 0 && y >= 0 && x < 5268 && y < 3516 ? `x ${x}  y ${y}` : ''; },
      onSelect: (hit, x, y) => { E.selected = hit; showZoom(zoom, hit, x, y); if (E.tab === 'records') TAB.records(body); },
    });
    TAB[E.tab](body);
  })();
}

async function showZoom(box, hit, x, y) {
  const cx = hit ? (hit.record.x ?? hit.record.x0) : x, cy = hit ? (hit.record.y ?? hit.record.y0) : y;
  const r = await act('preview', [cx, cy, 24]);
  const info = hit ? h('p', {}, h('b', {}, t('kind.' + hit.kind)), ' ', recordText(hit.kind, hit.record), ' ', h('span', { class: 'tag ' + hit.source }, t('src.' + hit.source))) : h('p', {}, `x ${x} y ${y}`);
  if (!r || !r.available) return clear(box, h('div', {}, info, h('p', { class: 'muted' }, t('x.no_frames'))));
  const a = h('canvas', {}), b = h('canvas', {});
  drawPatch(a, r.before, r.defects);
  drawPatch(b, r.after);
  clear(box, h('div', {}, a, h('div', { class: 'cap' }, t('x.before'))), h('div', {}, b, h('div', { class: 'cap' }, t('x.after_est'))),
    h('div', {}, info, h('p', { class: 'muted' }, t('x.estimate_note', { x: r.x, y: r.y, n: r.size }))));
}

async function reloadDraft(r) {
  if (!r) return;
  E.draft = r;
  if (E.map) E.map.update(r.records);
  const s = await act('summary');
  if (s) S.sum = s;
}

const FIELDS = { pixels: ['x', 'y'], columns: ['x', 'y0', 'y1'], double_columns: ['x', 'y0', 'y1'], rows: ['y', 'x0', 'x1'] };

async function editRecord(kind, old) {
  const inputs = {};
  const fields = FIELDS[kind];
  const body = h('div', {}, fields.map((f) => h('p', {}, h('label', {}, f, ' ', inputs[f] = h('input', { type: 'number', min: 0, max: 65535, value: old ? old[f] : '' })))));
  const ok = await modal(old ? t('x.edit') : t('x.add'), body, [{ label: t('btn.cancel'), value: false }, { label: t('btn.ok'), value: true, kind: 'primary' }]);
  if (!ok) return null;
  const rec = {};
  for (const f of fields) rec[f] = parseInt(inputs[f].value, 10);
  return rec;
}

const TAB = {
  records(body) {
    const d = E.draft;
    if (!d) return;
    const kindSel = h('select', { onchange: (e) => { E.filter.kind = e.target.value; TAB.records(body); } },
      ['all', 'pixels', 'columns', 'double_columns', 'rows', 'clusters'].map((k) => h('option', { value: k, selected: E.filter.kind === k }, k === 'all' ? t('x.all_kinds') : t('kind.' + k))));
    const srcSel = h('select', { onchange: (e) => { E.filter.source = e.target.value; TAB.records(body); } },
      ['all', 'factory', 'new'].map((k) => h('option', { value: k, selected: E.filter.source === k }, k === 'all' ? t('x.all_sources') : t('src.' + k))));
    const addSel = h('select', {}, Object.keys(FIELDS).map((k) => h('option', { value: k }, t('kind.' + k))));
    const rows = [];
    for (const kind of Object.keys(d.records)) {
      if (E.filter.kind !== 'all' && E.filter.kind !== kind) continue;
      for (const item of d.records[kind]) {
        if (E.filter.source !== 'all' && E.filter.source !== item.source) continue;
        const locked = item.source === 'factory' && !d.factory_unlocked;
        const sel = E.selected && E.selected.record === item.record;
        const actions = locked ? h('span', { class: 'muted' }, t('x.locked')) : h('span', {},
          FIELDS[kind] ? h('button', { class: 'link', onclick: async () => {
            const rec = await editRecord(kind, item.record);
            if (rec) reloadDraft(await act('draft_edit', ['replace', kind, item.record, rec])).then(() => TAB.records(body));
          } }, t('x.edit')) : null,
          kind === 'clusters' ? h('button', { class: 'link', onclick: async () => { reloadDraft(await act('draft_edit', ['split', kind, item.record])).then(() => TAB.records(body)); } }, t('x.split')) : null,
          h('button', { class: 'link', onclick: async () => { reloadDraft(await act('draft_edit', ['remove', kind, item.record])).then(() => TAB.records(body)); } }, t('x.delete')));
        const pick = () => {
          const r = item.record;
          E.selected = { kind, ...item };
          if (E.map) { E.map.focus(r.x ?? r.x0, r.y ?? r.y0, 1.5); E.map.select(E.selected); }
          if (E.zoom) showZoom(E.zoom, E.selected);
          TAB.records(body);
        };
        rows.push(h('tr', { class: 'pick' + (sel ? ' sel' : ''), onclick: (e) => { if (!e.target.closest('.acts')) pick(); } },
          h('td', {}, h('button', { class: 'link' }, t('kind.' + kind))),
          h('td', { class: 'mono' }, recordText(kind, item.record)), h('td', {}, h('span', { class: 'tag ' + item.source }, t('src.' + item.source))), h('td', { class: 'acts' }, actions)));
      }
    }
    const unlock = h('input', { type: 'checkbox', checked: d.factory_unlocked, onchange: async (e) => {
      if (e.target.checked && !(await modal(t('x.unlock_title'), h('p', {}, t('x.unlock_warn')), [{ label: t('btn.cancel'), value: false }, { label: t('x.unlock'), value: true, kind: 'danger' }]))) { e.target.checked = false; return; }
      await saveSettings({ factory_unlocked: e.target.checked });
      reloadDraft(await act('draft')).then(() => TAB.records(body));
    } });
    clear(body,
      h('div', { class: 'row' }, kindSel, srcSel, h('span', { class: 'muted' }, t('x.count', { n: rows.length }))),
      h('div', { class: 'row' }, addSel, h('button', { onclick: async () => {
        const kind = addSel.value;
        const rec = await editRecord(kind, null);
        if (rec) reloadDraft(await act('draft_edit', ['add', kind, null, rec])).then(() => TAB.records(body));
      } }, t('x.add')),
      h('button', { onclick: async () => { const r = await act('draft_export'); if (r) toast(t('x.exported', { path: r.path })); } }, t('x.export_json')),
      h('button', { onclick: async () => {
        if (await modal(t('x.reset'), h('p', {}, t('x.reset_warn')), [{ label: t('btn.cancel'), value: false }, { label: t('x.reset'), value: true, kind: 'danger' }])) reloadDraft(await act('draft_reset')).then(() => TAB.records(body));
      } }, t('x.reset'))),
      h('details', {}, h('summary', {}, t('x.import_json')), filePicker('json', false, async (p) => { reloadDraft(await act('draft_import', [p[0]])).then(() => TAB.records(body)); })),
      h('table', {}, h('tr', {}, h('th', {}, t('x.kind')), h('th', {}, t('x.coords')), h('th', {}, t('x.source')), h('th', {}, '')), rows),
      h('p', { class: 'muted' }, h('label', {}, unlock, ' ', t('x.unlock_label'))));
  },

  checks(body) {
    const d = E.draft;
    clear(body, h('h3', {}, t('x.checks_title')), problems(d.problems, d.warnings), stats(d.stats),
      h('ul', { class: 'checks' }, h('li', {}, t('check.version')), h('li', {}, t('check.margin')), h('li', {}, t('check.cluster')), h('li', {}, t('check.factory'))));
  },

  async chip(body) {
    const r = await act('chip_info');
    if (!r) return;
    clear(body, h('p', {}, t('x.chip_intro', { key: r.identity.key, sha: short(r.sha256, 16) })),
      h('table', {}, h('tr', {}, h('th', {}, t('x.item')), h('th', {}, t('x.offset')), h('th', {}, t('x.size')), h('th', {}, 'SHA-256')),
        r.items.map((i) => h('tr', {}, h('td', {}, i.name), h('td', { class: 'mono' }, '0x' + i.offset.toString(16)), h('td', {}, i.size), h('td', { class: 'mono' }, short(i.sha256))))),
      h('h3', {}, 'CCDDATA'),
      h('table', {}, r.ccddata.map((i) => h('tr', {}, h('td', {}, i.name), h('td', {}, i.size), h('td', { class: 'mono' }, short(i.sha256))))),
      h('h3', {}, t('x.backups')),
      h('table', {}, (S.sum.backups || []).map((b) => h('tr', {}, h('td', {}, b.time), h('td', {}, b.source), h('td', { class: 'mono' }, short(b.sha256)),
        h('td', {}, b.sha256 === S.sum.baseline ? t('x.baseline') : b.usable ? '' : '✗')))));
  },

  async compare(body) {
    const first = await act('compare', ['baseline', 'draft']);
    if (!first) return;
    const label = (s) => s === 'baseline' ? t('x.baseline') : s === 'draft' ? t('x.draft') : s.replace(/^(backup|package):(.{0,24}).*/, (m, k, v) => t('x.' + k) + ' ' + v);
    const a = h('select', {}, first.sources.map((s) => h('option', { value: s, selected: s === 'baseline' }, label(s))));
    const b = h('select', {}, first.sources.map((s) => h('option', { value: s, selected: s === 'draft' }, label(s))));
    const out = h('div', {});
    const show = (r) => clear(out, Object.entries(r.diff).map(([kind, d]) => (d.only_a.length || d.only_b.length) ? h('div', {},
      h('h3', {}, t('kind.' + kind), ` (${t('x.same', { n: d.both })})`),
      d.only_a.map((x) => h('div', { class: 'mono' }, '− ' + recordText(kind, x))), d.only_b.map((x) => h('div', { class: 'mono' }, '+ ' + recordText(kind, x)))) : null),
      Object.values(r.diff).every((d) => !d.only_a.length && !d.only_b.length) ? h('p', {}, t('x.identical')) : null);
    clear(body, h('div', { class: 'row' }, h('label', { class: 'pair' }, 'A ', a), h('label', { class: 'pair' }, 'B ', b), h('button', { onclick: async () => { const r = await act('compare', [a.value, b.value]); if (r) show(r); } }, t('x.compare'))), out);
    show(first);
  },

  write(body) {
    const sum = S.sum;
    const method = sum.method || 'sd';
    const d = E.draft;
    const radio = (m) => h('label', {}, h('input', { type: 'radio', name: 'method', checked: method === m, onchange: async () => { if (await act('set_method', [m])) await refresh(); } }), ' ', t('method.' + m), '  ');
    const pkg = sum.package && sum.package.method === method ? sum.package : null;
    const checks = h('ul', { class: 'checks' },
      h('li', { class: d.problems.length ? 'bad' : '' }, t('x.w_draft')), h('li', {}, t('x.w_base')),
      h('li', { class: pkg ? '' : 'todo' }, t('x.w_image')), h('li', { class: pkg ? '' : 'todo' }, t('x.w_only')));
    let vol = null;
    const parts = [h('div', { class: 'row' }, t('x.method'), radio('sd'), radio('usb')), checks,
      h('div', { class: 'row' }, h('button', { class: 'primary', disabled: d.problems.length > 0, onclick: async () => {
        const r = await act('build_package', [true], t('busy.package'));
        if (r) { S.sum = r; TAB.write(body); }
      } }, pkg ? t('x.rebuild') : t('g.package.build')),
      pkg ? h('button', { onclick: async () => { const r = await act('export_package'); if (r) toast(t('x.exported', { path: r.path })); } }, t('x.export_pkg')) : null)];
    if (pkg) parts.push(h('p', { class: 'muted mono' }, `${pkg.id} · ${short(pkg.sha256, 16)}`));
    if (method === 'sd') {
      parts.push(h('h3', {}, t('x.card')), volumePicker((v) => { vol = v; }),
        h('div', { class: 'row' },
          h('button', { class: 'danger', disabled: !pkg, onclick: async () => {
            if (!vol) return toast(t('vol.pick_first'), true);
            const typed = await confirmTyped(t('g.write.confirm_title'), [t('g.write.confirm_sd', { label: vol.label || vol.path })]);
            if (typed != null && await act('sd_prepare_write', [vol.id, typed, false, true], t('busy.card'))) { toast(t('g.card_ready_ejected')); await refresh(); }
          } }, t('g.write.sd_prepare')),
          h('button', { onclick: async () => {
            if (!vol) return toast(t('vol.pick_first'), true);
            const heard = await modal(t('g.write.sd_after'), h('p', {}, t('x.heard_q')), [{ label: t('btn.no'), value: false }, { label: t('btn.yes'), value: true, kind: 'primary' }]);
            const r = await act('sd_collect_write', [vol.id, heard], t('busy.read'));
            if (r) {
              S.sum = r;
              toast(t({ write: 'g.write.recorded', rollback: 'x.rolled_back' }[r.recorded] || 'g.write.not_recorded'), !r.recorded);
              TAB.write(body);
            }
          } }, t('g.write.collect'))),
        h('h3', {}, t('g.verify.sd_title')), h('p', { class: 'muted' }, t('g.verify.sd_intro')),
        h('div', { class: 'row' },
          h('button', { onclick: async () => {
            if (!vol) return toast(t('vol.pick_first'), true);
            const r = await act('sd_prepare_backup', [vol.id], t('busy.card'));
            if (r) toast(r.report.ejected ? t('g.card_ready_ejected') : t('g.card_ready_not_ejected'), !r.report.ejected);
          } }, t('g.backup.prepare')),
          h('button', { disabled: !(sum.written || []).length && !sum.rolled_back, onclick: async () => {
            if (!vol) return toast(t('vol.pick_first'), true);
            const r = await act('sd_collect_backup', [vol.id, 'verify'], t('busy.read'));
            if (r) { S.sum = r; toast(r.verify_ok ? t('g.verify.ok') : t('g.verify.bad'), !r.verify_ok); }
          } }, t('g.verify.compare'))),
        h('h3', {}, t('x.rollback')), h('p', { class: 'muted' }, t('x.rollback_note'), ' ', h('code', {}, 'ep e 0 0 · ep l 0 0')),
        h('button', { class: 'danger', onclick: async () => {
          if (!vol) return toast(t('vol.pick_first'), true);
          const typed = await confirmTyped(t('x.rollback'), [t('x.rollback_confirm')]);
          if (typed != null && await act('sd_prepare_write', [vol.id, typed, true, true], t('busy.card'))) toast(t('g.card_ready_ejected'));
        } }, t('x.rollback_card')));
    } else {
      parts.push(h('h3', {}, 'USB'), h('div', { class: 'row' },
        h('button', { onclick: async () => { const r = await act('usb_status', [], t('busy.usb')); if (r) toast(`${r.camera.model} · ${r.camera.version} · ${r.camera.can_write ? '✓' : '✗'}`); } }, t('g.write.usb_check')),
        h('button', { class: 'danger', disabled: !pkg, onclick: async () => {
          const typed = await confirmTyped(t('g.write.confirm_title'), [t('g.write.confirm_usb')]);
          if (typed != null) { const r = await act('usb_write', [typed, true], t('busy.usb_write')); if (r) { S.sum = r; toast(t('g.write.usb_done')); } }
        } }, t('g.write.usb_write')),
        h('button', { onclick: async () => { const r = await act('usb_verify', [], t('busy.usb')); if (r) { S.sum = r; toast(r.result.ok ? t('g.verify.ok') : t('g.verify.bad'), !r.result.ok); } } }, t('g.verify.usb_read'))),
        h('div', { class: 'banner warn' }, t('g.write.usb_power')));
    }
    clear(body, parts);
  },

  async log(body) {
    const r = await act('audit');
    if (!r) return;
    // one entry per block: time and action on a line, the details below (key: value, long hashes shortened)
    const val = (v) => (typeof v === 'string' && /^[0-9a-f]{40,}$/.test(v) ? v.slice(0, 12) + '…' : typeof v === 'object' ? JSON.stringify(v) : String(v));
    clear(body, h('div', { class: 'log' }, r.entries.slice().reverse().map((e) => {
      const { time, action, ...rest } = e;
      return h('div', { class: 'logentry' },
        h('div', {}, h('span', { class: 'mono muted' }, time.replace('T', ' ').slice(0, 19)), ' ', h('b', {}, t('log.' + action))),
        h('div', { class: 'mono logdetail' }, Object.entries(rest).map(([k, v]) => h('span', {}, k + ': ' + val(v)))));
    })));
  },
};
