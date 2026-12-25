// Guided mode: seven steps; a step opens only when all steps before it are done.  The rules are checked by the Python side.
import { h, clear, toast } from './dom.js';
import { t, errText } from './i18n.js';
import { S, act, refresh, render, reloadInfo, short } from './app.js';
import { volumePicker, filePicker, confirmTyped, problems, stats } from './widgets.js';
import { SensorMap } from './sensor.js';

// append, leaving out empty parts (DOM append would print "null")
const add = (el, ...kids) => { for (const k of kids.flat()) if (k) el.append(k); };

const STEPS = ['method', 'backup', 'frames', 'detect', 'package', 'write', 'verify'];

function stepStates() {
  if (S.sum.steps) return S.sum.steps;
  const method = !!S.settings.method;           // no camera yet: only steps 1 and 2
  return STEPS.map((s, i) => ({ step: s, done: s === 'method' && method, available: i === 0 || (i === 1 && method) }));
}

export function renderGuided(main) {
  const states = stepStates();
  if (!S.step || !states.find((s) => s.step === S.step && s.available)) {
    S.step = (states.find((s) => s.available && !s.done) || states.filter((s) => s.available).pop()).step;
  }
  const side = h('nav', { class: 'steps' }, states.map((s, i) => {
    const cls = 'step' + (s.done ? ' done' : '') + (s.step === S.step ? ' current' : '') + (s.available ? '' : ' locked');
    return h('div', { class: cls, onclick: () => { if (s.available) { S.step = s.step; render(); } } },
      h('span', { class: 'n' }, s.done ? '✓' : s.available ? String(i + 1) : '🔒'), t('step.' + s.step));
  }), h('p', { class: 'note' }, t('g.locked_note')));
  const page = h('div', { class: 'inner' });
  main.append(side, h('section', { class: 'page' }, page));
  PAGES[S.step](page);
}

const next = () => { S.step = null; refresh(); };

const PAGES = {
  method(page) {
    const cur = S.sum.method || S.settings.method;
    const card = (m) => h('div', { class: 'card' + (cur === m ? ' on' : ''), onclick: async () => {
      if (await act('set_method', [m])) { await reloadInfo(); next(); }
    } }, h('h3', {}, t('method.' + m), m === 'sd' ? ' ' + t('g.recommended') : ''), h('p', {}, t('g.method.' + m)),
      h('ul', { class: 'list muted' }, [1, 2].map((i) => h('li', {}, t(`g.method.${m}.p${i}`)))));
    add(page, h('h2', {}, t('step.method')), h('p', {}, t('g.method.intro')), h('div', { class: 'choice' }, card('sd'), card('usb')),
      h('div', { class: 'banner info' }, t('g.method.both_backup')));
  },

  backup(page) {
    add(page, h('h2', {}, t('g.backup.title')), h('p', {}, t('g.backup.why')));
    const sum = S.sum;
    if (sum.baseline) {
      const b = sum.backups.find((x) => x.sha256 === sum.baseline);
      add(page, h('div', { class: 'banner ok' }, t('g.backup.have', { key: sum.identity.key, date: b.time, sha: short(b.sha256, 16) })),
        h('p', {}, h('button', { class: 'primary', onclick: next }, t('btn.next'))));
    }
    const unusable = (sum.backups || []).filter((b) => !b.usable);
    for (const b of unusable) add(page, h('div', { class: 'banner danger' }, t('g.backup.unusable', { date: b.time }), ' ', b.problems.join('; ')));
    let vol = null;
    const state = { made: false };
    const prep = h('button', { class: 'primary', disabled: true, onclick: async () => {
      const r = await act('sd_prepare_backup', [vol.id], t('busy.card'));
      if (r) { toast(r.report.ejected ? t('g.card_ready_ejected') : t('g.card_ready_not_ejected'), !r.report.ejected); state.made = true; draw(); }
    } }, t('g.backup.prepare'));
    const collectBox = h('div', {});
    const draw = () => {
      clear(collectBox, state.made ? h('div', { class: 'card' },
        h('h3', {}, t('g.backup.after_title')),
        h('ol', { class: 'howto' }, [1, 2, 3].map((i) => h('li', {}, t('g.backup.cam' + i)))),
        volumePicker((v) => { state.back = v; }),
        h('button', { class: 'primary', onclick: async () => {
          if (!state.back) return toast(t('vol.pick_first'), true);
          const r = await act('sd_collect_backup', [state.back.id], t('busy.read'));
          if (r) { await reloadInfo(); S.sum = r; toast(t('g.backup.done')); next(); }
        } }, t('g.backup.collect'))) : null);
    };
    add(page, h('div', { class: 'card' },
      h('h3', {}, t('g.backup.card_title')),
      h('ol', { class: 'howto' }, h('li', {}, t('g.backup.s1')), h('li', {}, t('g.backup.s2'), ' ', h('code', {}, 'ep s 0 0'))),
      volumePicker((v) => { vol = v; prep.disabled = false; }), h('div', { class: 'row' }, prep)), collectBox);
    draw();
    add(page, h('details', { class: 'card' }, h('summary', {}, t('g.backup.file_title')), h('p', { class: 'muted' }, t('g.backup.file_why')),
      filePicker('chip', false, async (paths) => {
        const r = await act('import_backup_file', [paths[0]], t('busy.check'));
        if (r) { await reloadInfo(); S.sum = r; next(); }
      })));
  },

  frames(page) {
    add(page, h('h2', {}, t('g.frames.title')), h('ol', { class: 'howto' }, [1, 2, 3, 4, 5].map((i) => h('li', {}, t('g.frames.s' + i)))),
      h('div', { class: 'banner info' }, t('g.frames.flat_note')));
    const chosen = { dark: [], flat: [] };
    const show = h('div', {});
    const drawn = () => clear(show, ['dark', 'flat'].map((k) => h('p', {}, t('g.frames.' + k), `: ${chosen[k].length} `,
      h('span', { class: 'muted' }, chosen[k].map((p) => p.split(/[\\/]/).pop()).join(', ')))));
    const fr = S.sum.frames;
    if (fr) { chosen.dark = fr.dark; chosen.flat = fr.flat || []; }
    drawn();
    add(page, h('div', { class: 'card' },
      h('h3', {}, t('g.frames.dark')), filePicker('dng', true, (p) => { chosen.dark = p; drawn(); }, t('g.frames.pick_dark')),
      h('h3', {}, t('g.frames.flat')), filePicker('dng', true, (p) => { chosen.flat = p; drawn(); }, t('g.frames.pick_flat')),
      show,
      h('div', { class: 'row' }, h('button', { class: 'primary', onclick: async () => {
        const r = await act('import_frames', [chosen.dark, chosen.flat], t('busy.frames'));
        if (r) { S.sum = r; next(); }
      } }, t('g.frames.import')))));
  },

  detect(page) {
    add(page, h('h2', {}, t('g.detect.title')), h('p', {}, t('g.detect.intro')));
    const d = S.sum.detection;
    add(page, h('div', { class: 'row' }, h('button', { class: 'primary', onclick: async () => {
      const r = await act('run_detection', [], t('busy.detect'));
      if (r) { S.sum = r; render(); }
    } }, d ? t('g.detect.again') : t('g.detect.run'))));
    if (!d) return;
    add(page, h('div', { class: 'card' }, h('h3', {}, t('g.detect.found')),
      h('p', {}, t('g.detect.counts', { p: d.pixels, c: d.columns + d.column_segments, r: d.rows + d.row_segments, k: d.clusters })),
      h('p', { class: 'muted' }, t('g.detect.merged'))));
    const holder = h('div', { class: 'card' }, h('h3', {}, t('g.detect.map')), h('p', { class: 'muted' }, h('span', { class: 'dot factory' }), t('map.factory'), '  ', h('span', { class: 'dot new' }), t('map.new'), '  ', h('span', { class: 'dot overlay' }), t('map.overlay')));
    const box = h('div', { class: 'mapwrap' });
    box.style.height = '360px';
    holder.append(box);
    add(page, holder, h('p', {}, h('button', { class: 'primary', onclick: next }, t('btn.next'))));
    (async () => {
      const [dr, pts] = await Promise.all([act('draft'), act('detection_points')]);
      if (dr && pts) new SensorMap(box, { records: dr.records, overlay: pts.points });
    })();
  },

  package(page) {
    add(page, h('h2', {}, t('g.package.title')), h('p', {}, t('g.package.intro')));
    const d = S.sum.draft;
    if (d) add(page, h('div', { class: 'card' }, h('h3', {}, t('g.package.checks')), problems(d.problems, d.warnings), stats(d.stats)));
    const p = S.sum.package;
    if (p) {
      add(page, h('div', { class: 'banner ok' }, t('g.package.ready', { id: p.id, method: t('method.' + p.method) })),
        h('ul', { class: 'checks' }, p.checks.map((c) => h('li', {}, t('chk.' + c)))),
        p.warnings.length ? problems([], p.warnings) : null,
        h('p', {}, h('button', { class: 'primary', onclick: next }, t('btn.next'))));
      return;
    }
    add(page, h('div', { class: 'row' }, h('button', { class: 'primary', disabled: d && d.problems.length > 0, onclick: async () => {
      const r = await act('build_package', [], t('busy.package'));
      if (r) { S.sum = r; render(); }
    } }, t('g.package.build'))));
  },

  write(page) {
    const sum = S.sum;
    add(page, h('h2', {}, t('g.write.title')));
    const last = (sum.written || []).slice(-1)[0];
    if (last && sum.package && last.package === sum.package.id) {
      add(page, h('div', { class: 'banner ok' }, t('g.write.done', { time: last.time })), h('p', {}, h('button', { class: 'primary', onclick: next }, t('btn.next'))));
    }
    const battery = h('input', { type: 'checkbox' });
    add(page, h('div', { class: 'card' }, h('h3', {}, t('g.write.before')), h('ul', { class: 'checks' },
      h('li', {}, t('g.write.backup_ok')), h('li', {}, t('g.write.package_ok')),
      h('li', { class: 'todo' }, h('label', {}, battery, ' ', t('g.write.battery'))))));
    if (sum.method === 'sd') writeSD(page, battery); else writeUSB(page, battery);
  },

  verify(page) {
    const sum = S.sum;
    add(page, h('h2', {}, t('g.verify.title')));
    if (sum.verified) {
      add(page, h('div', { class: 'banner ' + (sum.verified.ok ? 'ok' : 'danger') }, sum.verified.ok ? t('g.verify.ok') : t('g.verify.bad')));
    }
    const last = (sum.written || []).slice(-1)[0];
    if (last && last.method === 'usb') {
      add(page, h('div', { class: 'card' }, h('h3', {}, t('g.verify.usb_title')), h('ol', { class: 'howto' }, [1, 2].map((i) => h('li', {}, t('g.verify.usb' + i)))),
        h('button', { class: 'primary', onclick: async () => {
          const r = await act('usb_verify', [], t('busy.usb'));
          if (r) { S.sum = r; render(); }
        } }, t('g.verify.usb_read'))));
    }
    const state = { made: false };
    let vol = null;
    const after = h('div', {});
    const draw = () => clear(after, state.made ? h('div', { class: 'card' }, h('ol', { class: 'howto' }, [1, 2, 3].map((i) => h('li', {}, t('g.backup.cam' + i)))),
      volumePicker((v) => { state.back = v; }),
      h('button', { class: 'primary', onclick: async () => {
        if (!state.back) return toast(t('vol.pick_first'), true);
        const r = await act('sd_collect_backup', [state.back.id, 'verify'], t('busy.read'));
        if (r) { S.sum = r; render(); }
      } }, t('g.verify.compare'))) : null);
    add(page, h('div', { class: 'card' }, h('h3', {}, t('g.verify.sd_title')), h('p', {}, t('g.verify.sd_intro')),
      volumePicker((v) => { vol = v; }),
      h('button', { onclick: async () => {
        if (!vol) return toast(t('vol.pick_first'), true);
        const r = await act('sd_prepare_backup', [vol.id], t('busy.card'));
        if (r) { state.made = true; draw(); }
      } }, t('g.backup.prepare'))), after);
    draw();
    add(page, h('div', { class: 'banner info' }, t('g.verify.reshoot')));
  },
};

function writeSD(page, battery) {
  let vol = null;
  add(page, h('div', { class: 'card' }, h('h3', {}, t('g.write.sd_title')),
    h('p', {}, t('g.write.sd_does'), ' ', h('code', {}, 'ep e 0 0 · ep l 0 0 · song')),
    volumePicker((v) => { vol = v; }),
    h('div', { class: 'row' }, h('button', { class: 'danger', onclick: async () => {
      if (!battery.checked) return toast(t('g.write.battery_first'), true);
      if (!vol) return toast(t('vol.pick_first'), true);
      const typed = await confirmTyped(t('g.write.confirm_title'), [t('g.write.confirm_sd', { label: vol.label || vol.path })]);
      if (typed == null) return;
      const r = await act('sd_prepare_write', [vol.id, typed], t('busy.card'));
      if (r) { toast(r.report.ejected ? t('g.card_ready_ejected') : t('g.card_ready_not_ejected'), !r.report.ejected); await refresh(); }
    } }, t('g.write.sd_prepare')))));
  const st = { back: null };
  const heard = h('input', { type: 'checkbox' });
  add(page, h('div', { class: 'card' }, h('h3', {}, t('g.write.sd_after')),
    h('ol', { class: 'howto' }, [1, 2, 3, 4].map((i) => h('li', {}, t('g.write.cam' + i, { label: S.sum.card_label })))),
    h('div', { class: 'banner danger' }, t('g.write.wrong_camera')),
    volumePicker((v) => { st.back = v; }),
    h('p', {}, h('label', {}, heard, ' ', t('g.write.heard'))),
    h('button', { class: 'primary', onclick: async () => {
      if (!st.back) return toast(t('vol.pick_first'), true);
      const r = await act('sd_collect_write', [st.back.id, heard.checked], t('busy.read'));
      if (r) {
        S.sum = r;
        toast(t({ write: 'g.write.recorded', rollback: 'x.rolled_back' }[r.recorded] || 'g.write.not_recorded'), !r.recorded);
        S.step = null; render();
      }
    } }, t('g.write.collect'))));
}

function writeUSB(page, battery) {
  const camBox = h('div', {}, h('p', { class: 'muted' }, t('g.write.usb_connect')));
  add(page, h('div', { class: 'card' }, h('h3', {}, t('g.write.usb_title')),
    h('ol', { class: 'howto' }, [1, 2, 3].map((i) => h('li', {}, t('g.write.usb' + i)))), camBox,
    h('div', { class: 'row' },
      h('button', { onclick: async () => {
        const r = await act('usb_status', [], t('busy.usb'));
        if (r) clear(camBox, h('p', {}, `${r.camera.model} · ${r.camera.version} · ${r.camera.serial} `, r.camera.can_write ? '✓' : '✗ ' + t('g.write.usb_unsupported')));
      } }, t('g.write.usb_check')),
      h('button', { class: 'danger', onclick: async () => {
        if (!battery.checked) return toast(t('g.write.battery_first'), true);
        const typed = await confirmTyped(t('g.write.confirm_title'), [t('g.write.confirm_usb')]);
        if (typed == null) return;
        const r = await act('usb_write', [typed], t('busy.usb_write'));
        if (r) { S.sum = r; toast(t('g.write.usb_done')); S.step = null; render(); }
      } }, t('g.write.usb_write')))),
  h('div', { class: 'banner warn' }, t('g.write.usb_power')));
}
