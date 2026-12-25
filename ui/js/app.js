import { call, ready } from './api.js';
import { h, clear, toast, modal, busy } from './dom.js';
import { t, errText, setLang, lang, guessLang } from './i18n.js';
import { renderGuided } from './guided.js';
import { renderExpert } from './expert.js';

// Application state, shared by both modes: one workspace (camera), one draft.
export const S = { info: null, sum: { workspace: null }, mode: 'guided', step: null, settings: {} };

// Errors the user must act on: they stay on the screen until confirmed.
const CRITICAL = ['usb.uncertain', 'usb.readback', 'sd.undo'];

// Call the Python side; on failure show the error and return null.
export async function act(name, args = [], label = null) {
  const p = call(name, ...args);
  const r = label ? await busy(label, p) : await p;
  if (!r.ok) {
    if (CRITICAL.includes(r.error.code)) {
      await modal(t('critical.title'), h('p', {}, errText(r.error)), [{ label: t('critical.ok'), value: true, kind: 'primary' }]);
      await refresh();
    } else toast(errText(r.error), true);
    return null;
  }
  return r;
}

export async function refresh() {
  const r = await act('summary');
  if (r) S.sum = r;
  render();
}

export async function saveSettings(changes) {
  const r = await act('set_settings', [changes]);
  if (r) S.settings = r.settings;
  return r;
}

export const fmtBytes = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + ' GB' : n >= 1e6 ? (n / 1e6).toFixed(1) + ' MB' : n + ' B');
export const short = (s, n = 12) => (s ? String(s).slice(0, n) : '');

function header() {
  const sum = S.sum;
  const st = document.getElementById('status');
  const items = [];
  if (sum.workspace) {
    const id = sum.identity || {};
    items.push(h('span', {}, t('hdr.camera'), ' ', h('b', {}, id.key || '?'), sum.body_serial ? ` · ${t('hdr.body')} ••••${String(sum.body_serial).slice(-3)}` : ''));
    const base = (sum.backups || []).find((b) => b.sha256 === sum.baseline);
    items.push(h('span', { class: 'sep' }, '|'), h('span', {}, t('hdr.baseline'), ' ', base ? h('b', {}, base.time.slice(0, 10) + ' ✓') : h('b', {}, t('hdr.none'))));
    if (sum.draft) items.push(h('span', { class: 'sep' }, '|'), h('span', {}, t('hdr.draft'), ' ', h('b', {}, sum.draft.modified ? t('hdr.modified') : t('hdr.unchanged'))));
  } else {
    items.push(h('span', {}, t('hdr.camera'), ' ', h('b', {}, t('hdr.unknown'))));
  }
  const method = sum.method || S.settings.method;
  items.push(h('span', { class: 'sep' }, '|'), h('span', {}, t('hdr.method'), ' ', h('b', {}, method ? t('method.' + method) : '—')));
  clear(st, items);

  const sel = document.getElementById('camera');
  const list = S.info.workspaces || [];
  sel.classList.toggle('hidden', list.length < 2);
  clear(sel, list.map((w) => h('option', { value: w.id, selected: w.id === sum.workspace }, w.id)));
  for (const b of document.querySelectorAll('#mode button')) {
    b.classList.toggle('on', b.dataset.mode === S.mode);
    b.textContent = t('mode.' + b.dataset.mode);
  }
  document.getElementById('lang').textContent = lang() === 'zh' ? 'EN' : '中文';
  document.getElementById('brand').textContent = t('app.title');
}

export function render() {
  header();
  const main = document.getElementById('main');
  clear(main);
  if (S.mode === 'guided') renderGuided(main);
  else renderExpert(main);
}

async function disclaimer() {
  const box = h('div', {}, h('p', {}, t('disc.intro')),
    h('ul', { class: 'list' }, [1, 2, 3, 4, 5].map((i) => h('li', {}, t('disc.p' + i)))));
  const tick = h('input', { type: 'checkbox', id: 'disc-ok' });
  box.append(h('p', {}, h('label', {}, tick, ' ', t('disc.accept'))));
  for (;;) {
    const v = await modal(t('disc.title'), box, [{ label: t('disc.continue'), value: () => tick.checked, kind: 'primary' }]);
    if (v) return saveSettings({ disclaimer_accepted: true });
  }
}

async function start() {
  await ready();
  const r = await call('app_info');
  if (!r.ok) { document.body.textContent = errText(r.error); return; }
  S.info = r;
  S.settings = r.settings || {};
  setLang(S.settings.language || guessLang());
  document.getElementById('ver').textContent = 'v' + r.version;
  document.getElementById('mode').addEventListener('click', (e) => {
    const m = e.target.dataset && e.target.dataset.mode;
    if (m) { S.mode = m; render(); }
  });
  document.getElementById('lang').addEventListener('click', async () => {
    setLang(lang() === 'zh' ? 'en' : 'zh');
    await saveSettings({ language: lang() });
    render();
  });
  document.getElementById('camera').addEventListener('change', async (e) => {
    const o = await act('open_workspace', [e.target.value]);
    if (o) { S.sum = o; S.step = null; render(); }
  });
  if (!S.settings.disclaimer_accepted) await disclaimer();
  const list = r.workspaces || [];
  if (r.current || list.length) {
    const pick = r.current || [...list].sort((a, b) => String(b.updated).localeCompare(String(a.updated)))[0].id;
    const o = await act('open_workspace', [pick]);
    if (o) S.sum = o;
  }
  render();
}

export async function reloadInfo() {
  const r = await act('app_info');
  if (r) { S.info = r; S.settings = r.settings || {}; }
}

start();
