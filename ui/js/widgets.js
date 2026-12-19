import { h, clear, modal } from './dom.js';
import { t, errText } from './i18n.js';
import { S, act, fmtBytes } from './app.js';

// List of cards to choose from.  onPick(volume) is called with a suitable card; unsuitable ones show why.
export function volumePicker(onPick) {
  const box = h('div', {});
  let chosen = null;
  const load = async () => {
    const r = await act('volumes');
    const vols = r ? r.volumes : [];
    const rows = vols.map((v) => {
      const bad = v.problems.length > 0;
      const contents = v.contents && v.contents.ini ? t('vol.has_' + v.contents.ini) : '';
      const el = h('div', { class: 'volume' + (bad ? ' bad' : '') + (chosen === v.id ? ' on' : '') },
        h('div', { class: 'what' }, h('b', {}, v.label || t('vol.nolabel')), ' ', h('span', { class: 'muted' }, `${v.path} · ${v.filesystem} · ${fmtBytes(v.size)}`),
          contents ? h('div', { class: 'muted' }, contents) : null,
          bad ? h('div', {}, v.problems.map((p) => h('div', { class: 'muted' }, '✗ ' + errText(p)))) : null),
        bad ? null : h('span', {}, chosen === v.id ? '✓' : ''));
      if (!bad) el.addEventListener('click', () => { chosen = v.id; onPick(v); load(); });
      return el;
    });
    clear(box, rows.length ? rows : h('p', { class: 'muted' }, t('vol.none')),
      h('div', { class: 'row' }, h('button', { class: 'small', onclick: load }, t('vol.refresh'))));
  };
  load();
  return box;
}

// File choice: the system dialog in the window; a text field for paths in the browser (development) mode.
export function filePicker(purpose, multiple, onPaths, label) {
  if (S.info.dialogs) {
    return h('button', { onclick: async () => { const r = await act('pick', [purpose]); if (r && r.paths.length) onPaths(r.paths); } }, label || t('file.choose'));
  }
  const area = multiple ? h('textarea', { rows: 3, placeholder: t('file.paths') }) : h('input', { type: 'text', size: 60, placeholder: t('file.path') });
  return h('div', {}, area, h('div', { class: 'row' }, h('button', {
    onclick: () => { const v = area.value.split('\n').map((s) => s.trim()).filter(Boolean); if (v.length) onPaths(v); },
  }, label || t('file.use'))));
}

// The user types the last 4 characters of the camera's serial number; the Python side checks them.
export async function confirmTyped(title, lines) {
  const input = h('input', { type: 'text', size: 8, maxlength: 4, autocomplete: 'off' });
  const body = h('div', {}, lines.map((l) => h('p', {}, l)), h('p', {}, t(S.sum.confirm_with === 'body' ? 'confirm.type_body' : 'confirm.type_ccd')), input);
  return modal(title, body, [{ label: t('btn.cancel'), value: null }, { label: t('btn.write'), value: () => input.value, kind: 'danger' }]);
}

export function problems(list, warnings = []) {
  if (!list.length && !warnings.length) return h('ul', { class: 'checks' }, h('li', {}, t('check.all_ok')));
  return h('ul', { class: 'checks' }, list.map((p) => h('li', { class: 'bad' }, errText(p))), warnings.map((p) => h('li', { class: 'warn' }, errText(p))));
}

export function stats(s) {
  const c = s.counts;
  return h('div', {},
    h('p', {}, ['pixels', 'columns', 'double_columns', 'rows', 'clusters'].map((k) => `${t('kind.' + k)} ${c[k]}`).join(' · ')),
    h('ul', { class: 'checks' },
      h('li', { class: s.record_bytes > s.record_limit ? 'bad' : '' }, t('check.record_bytes', { n: s.record_bytes, limit: s.record_limit })),
      h('li', { class: s.total_bytes > s.total_limit ? 'bad' : '' }, t('check.total_bytes', { n: s.total_bytes, limit: s.total_limit }))));
}

export function recordText(kind, r) {
  switch (kind) {
    case 'pixels': return `x ${r.x} y ${r.y}`;
    case 'columns': case 'double_columns': return `x ${r.x} · y ${r.y0}–${r.y1}`;
    case 'rows': return `y ${r.y} · x ${r.x0}–${r.x1}`;
    case 'clusters': return `x ${r.x} y ${r.y} · ${r.w}×${r.h} · ${t('kind.points', { n: r.mask.reduce((a, m) => a + m.toString(2).split('1').length - 1, 0) })}`;
    default: return JSON.stringify(r);
  }
}
