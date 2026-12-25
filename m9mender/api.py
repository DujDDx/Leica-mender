"""The interface between the user interface and the core.  Every method returns {'ok': True, ...} or
{'ok': False, 'error': {'code', 'params', 'text'}}.  The rules are checked here and in core, never only in the interface.

Used by app.py (pywebview: window.pywebview.api.<method>) and by server.py (browser on 127.0.0.1, for development).
"""
import functools
import hashlib
import json
import os
import shutil
import sys
import threading
import traceback

import numpy as np

from . import __version__
from .core import blemish, chip, detect, package, pwad
from .core.dng import RawImage
from .errors import MESSAGES, MenderError, problem
from .workspace import MIN_DARK_FRAMES, Workspace, default_home, read_json, write_json
from .write import ptp, sdcard, usb
from .write.volumes import system_backend


def endpoint(mutating=False):
    def wrap(fn):
        @functools.wraps(fn)
        def call(self, *args, **kwargs):
            if mutating and not self._lock.acquire(blocking=False):
                return {'ok': False, 'error': problem('app.busy')}
            try:
                out = fn(self, *args, **kwargs)
                return {'ok': True, **(out or {})}
            except MenderError as e:
                return {'ok': False, 'error': e.as_dict()}
            except Exception as e:      # never let the interface hang on an unexpected error
                traceback.print_exc()
                return {'ok': False, 'error': problem('app.internal', detail=f'{type(e).__name__}: {e}')}
            finally:
                if mutating:
                    self._lock.release()
        call.endpoint = True
        return call
    return wrap


def _tagged(base, records):
    """Records with their source: 'factory' (in the camera's own table) or 'new'."""
    out = {}
    for kind in blemish.KINDS:
        have = base.get(kind, [])
        out[kind] = [{'record': r, 'source': 'factory' if r in have else 'new'} for r in records.get(kind, [])]
    return out


class Api:
    def __init__(self, home=None, backend=None, transport=None):
        self._home = home or default_home()
        os.makedirs(self._home, exist_ok=True)
        self._backend = backend or system_backend()
        self._transport = transport or ptp.LibusbTransport
        self._workspace = None
        self._window = None         # set by app.py for file dialogs
        # Everything but the endpoints is private (leading _): pywebview hands every public attribute of this object,
        # nested objects included, to the page.  The workspace, card backend or USB transport must not be reachable
        # from there past the checks of the endpoints.
        self._lock = threading.Lock()
        self._mean = None           # (frames key, mean dark frame) for the preview

    def _attach(self, window):
        """app.py: the pywebview window, for native file dialogs."""
        self._window = window

    # ------------------------------------------------------------ helpers
    def _settings_path(self):
        return os.path.join(self._home, 'settings.json')

    def _settings(self):
        return read_json(self._settings_path(), {})

    def _ws(self):
        if not self._workspace:
            raise MenderError('app.no_workspace')
        return self._workspace

    def _volume(self, vid):
        v = self._backend.find(vid)
        if not v:
            raise MenderError('sd.missing', name=vid)
        return v

    @staticmethod
    def _confirm_key(ws):
        """What the user confirms a write with: the body serial number (on the camera, in the DNGs) if known."""
        st = ws.state()
        return st.get('body_serial') or st['identity']['key']

    @staticmethod
    def _current_package(ws):
        found = ws.package()        # checked against its manifest and the baseline
        if not found:
            raise MenderError('ws.step_locked', step=5, reason='no checked package')
        return found

    @classmethod
    def _methods(cls):
        """Names of the endpoints (what the development server lets through)."""
        return sorted(n for n in dir(cls) if not n.startswith('_') and getattr(getattr(cls, n), 'endpoint', False))

    # ------------------------------------------------------------ application
    @endpoint()
    def app_info(self):
        return {'version': __version__, 'platform': sys.platform, 'home': self._home, 'settings': self._settings(),
                'messages': MESSAGES, 'backend': self._backend.name, 'dialogs': self._window is not None,
                'workspaces': Workspace.list(self._home), 'current': self._workspace.id if self._workspace else None}

    @endpoint()
    def set_settings(self, changes):
        allowed = {'language', 'disclaimer_accepted', 'factory_unlocked', 'song'}
        if not isinstance(changes, dict) or set(changes) - allowed:
            raise MenderError('app.argument', detail='settings')
        s = self._settings()
        s.update(changes)
        write_json(self._settings_path(), s)
        if self._workspace and 'factory_unlocked' in changes:
            self._workspace.audit.add('settings', factory_unlocked=changes['factory_unlocked'])
        return {'settings': s}

    @endpoint()
    def pick(self, purpose):
        """Native file dialog (pywebview only).  purpose: 'dng', 'chip', 'json', 'folder'."""
        if self._window is None:
            raise MenderError('app.no_dialog')
        import webview
        if purpose == 'folder':
            got = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            types = {'dng': ('DNG (*.dng;*.DNG)',), 'chip': ('EEPROM.BIN (*.bin;*.BIN)',), 'json': ('JSON (*.json)',)}[purpose]
            got = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=purpose == 'dng', file_types=types)
        return {'paths': list(got or [])}

    # ------------------------------------------------------------ workspaces
    @endpoint()
    def open_workspace(self, wid):
        p = os.path.join(self._home, os.path.basename(wid))
        if not os.path.exists(os.path.join(p, 'state.json')):
            raise MenderError('app.no_workspace')
        self._workspace, self._mean = Workspace(p), None
        return self._summary()

    @endpoint()
    def summary(self):
        return self._summary()

    def _summary(self):
        if not self._workspace:
            return {'workspace': None}
        ws, st = self._workspace, self._workspace.state()
        out = {'workspace': ws.id, 'path': ws.path, 'identity': st.get('identity'), 'method': st.get('method'),
               'body_serial': st.get('body_serial'), 'backups': st.get('backups', []), 'baseline': st.get('baseline'),
               'frames': st.get('frames'), 'steps': ws.steps(), 'written': st.get('written', []),
               'verified': st.get('verified'), 'rolled_back': st.get('rolled_back'), 'package': None, 'draft': None, 'detection': None,
               'confirm_with': 'body' if st.get('body_serial') else 'ccd',
               'card_label': sdcard.label_for('write', (st.get('identity') or {}).get('key', ''))}
        if st.get('baseline'):
            d = ws.draft()
            out['draft'] = {'modified': d.get('modified', False), **ws.check_draft()}
        try:
            m = ws.package()
            out['package'] = m[0] if m else None
        except (MenderError, OSError):
            out['package'] = None
        det = ws.detection()
        if det:
            out['detection'] = {k: len(det[k]) for k in ('pixels', 'columns', 'column_segments', 'rows', 'row_segments', 'clusters')}
        return out

    @endpoint(mutating=True)
    def set_method(self, method):
        if method not in ('sd', 'usb'):
            raise MenderError('app.argument', detail='method')
        if self._workspace:
            self._workspace.update(method=method)
            self._workspace.audit.add('method', method=method)
        else:
            s = self._settings()
            s['method'] = method
            write_json(self._settings_path(), s)
        return self._summary()

    @endpoint(mutating=True)
    def import_backup_file(self, path):
        with open(path, 'rb') as f:
            data = f.read()
        return self._take_backup(data, f'file {os.path.basename(path)}')

    def _take_backup(self, data, source):
        ws, result = Workspace.from_backup(data, source, self._home)
        method = self._settings().get('method')
        if method and not ws.state().get('method'):
            ws.update(method=method)
        self._workspace, self._mean = ws, None
        return {'backup': result, **self._summary()}

    # ------------------------------------------------------------ SD cards
    @endpoint()
    def volumes(self):
        out = []
        for v in self._backend.volumes():
            info = v.as_dict()
            info['problems'] = sdcard.problems(v)
            try:
                info['contents'] = sdcard.inspect(v)
            except OSError:
                info['contents'] = None
            out.append(info)
        return {'volumes': out}

    @endpoint(mutating=True)
    def sd_prepare_backup(self, vid):
        r = sdcard.prepare(self._backend, self._volume(vid), 'backup', song=self._settings().get('song', True))
        if self._workspace:
            self._workspace.audit.add('sd_backup_card', files=r['files'], ejected=r['ejected'])
        return {'report': r}

    @endpoint(mutating=True)
    def sd_collect_backup(self, vid, purpose='backup'):
        """The backup card came back.  purpose 'verify': compare with what was written last."""
        verify = purpose == 'verify'
        should = self._ws().in_camera() if verify else None
        if verify and not should:
            raise MenderError('app.argument', detail='nothing was written yet')
        r = sdcard.collect(self._backend, self._volume(vid))
        data = r.pop('data')
        if not r['ok']:
            if self._workspace:
                self._workspace.audit.add('sd_collect', ok=False, error=r['error'], sha256=r['sha256'])
            raise MenderError(r['error']['code'], **r['error']['params'])
        if verify:
            here, there = self._ws().state()['identity']['key'], r['identity']['key']
            if there != here:           # keep the copy with its own camera, stay with this one
                Workspace.from_backup(data, 'sd card', self._home)
                raise MenderError('camera.wrong', detail=f'{there} / {here}')
        out = self._take_backup(data, 'sd card (verify)' if verify else 'sd card')
        if verify:
            method, want = should
            ok = (chip.Chip(data).ccddata if method == 'usb' else data) == want
            self._workspace.record_verify(ok, 'sd backup card', sha256=hashlib.sha256(data).hexdigest())
            out = {**out, **self._summary(), 'verify_ok': ok}
        return {**out, 'report': r}

    @endpoint(mutating=True)
    def sd_prepare_write(self, vid, confirm, rollback=False, expert=False):
        ws = self._ws()
        key = ws.state()['identity']['key']
        if rollback:
            data, pid = ws.baseline(), None
        else:
            if not expert:
                ws.require('write')
            m, data, _ = self._current_package(ws)
            if m['method'] != 'sd':
                raise MenderError('app.argument', detail='the package is for USB')
            pid = m['id']
        r = sdcard.prepare(self._backend, self._volume(vid), 'rollback' if rollback else 'write', data, key, confirm,
                           song=self._settings().get('song', True), confirm_key=self._confirm_key(ws))
        ws.update(card={'package': pid, 'rollback': rollback, 'sha256': hashlib.sha256(data).hexdigest(), 'volume': r['volume']['label']})
        ws.audit.add('sd_write_card', package=pid, rollback=rollback, files=r['files'], ejected=r['ejected'])
        return {'report': r}

    @endpoint(mutating=True)
    def sd_collect_write(self, vid, tune_heard):
        """The write card came back from the camera: remove the command file, record the write."""
        ws = self._ws()
        card = ws.state().get('card')
        if not card:
            raise MenderError('app.argument', detail='no write card was made')
        expected = ws.baseline() if card['rollback'] else ws.package(card['package'])[1]
        r = sdcard.collect(self._backend, self._volume(vid), expected=expected)
        entry = None
        if tune_heard and r['ok']:
            if card['rollback']:
                ws.record_rollback(card['sha256'])
            else:
                entry = ws.record_write(card['package'], 'sd', ini_removed=r['ini_removed'])
        if r['ok']:             # else it was another write card; ours is still out there
            ws.update(card=None)
        recorded = ('rollback' if card['rollback'] else 'write') if tune_heard and r['ok'] else None
        return {'report': r, 'write': entry, 'recorded': recorded, **self._summary()}

    # ------------------------------------------------------------ frames and detection
    @endpoint(mutating=True)
    def import_frames(self, dark, flat=()):
        ws = self._ws()
        infos, serials = [], set()
        for kind, paths in (('dark', dark), ('flat', flat)):
            for p in paths:
                name = os.path.basename(p)
                try:
                    img = RawImage(p)
                except Exception as e:
                    raise MenderError('dng.read', name=name, detail=str(e)) from None
                if not package.dng_model_supported(img.model) or img.is_mono:
                    raise MenderError('dng.model', name=name, model=img.model)
                if (img.width, img.height) != (blemish.DNG_W, blemish.DNG_H):
                    raise MenderError('dng.size', name=name, w=img.width, h=img.height)
                with open(p, 'rb') as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
                if img.serial:
                    serials.add(img.serial)
                infos.append({'kind': kind, 'path': p, 'name': name, 'sha256': digest, 'model': img.model,
                              'serial': img.serial, 'iso': img.iso, 'exposure': img.exposure, 'bits': img.stored_bits})
        known = ws.state().get('body_serial')
        if len(serials) > 1 or (known and serials and serials != {known}):
            raise MenderError('dng.serial', serials=', '.join(sorted(serials | ({known} if known else set()))))
        if len(dark) < MIN_DARK_FRAMES:
            raise MenderError('ws.frames', n=MIN_DARK_FRAMES)
        ws.set_frames(dark, flat, infos)
        if serials and not known:
            ws.update(body_serial=serials.pop())
        self._mean = None
        return self._summary()

    @endpoint(mutating=True)
    def run_detection(self, k=8.0, column_k=6.0, min_count=2, expert=False):
        ws = self._ws()
        if not expert:
            ws.require('detect')
        if not (ws.state().get('frames') or {}).get('dark'):
            raise MenderError('ws.frames', n=MIN_DARK_FRAMES)
        fr = ws.state()['frames']
        result = detect.analyze(fr['dark'], fr.get('flat', []), float(k), float(column_k), int(min_count))
        ws.save_detection(result)
        d = ws.draft()
        merged = blemish.from_defects(result, d['records'])
        ws.set_draft(merged, note='detection')
        return self._summary()

    # ------------------------------------------------------------ draft
    @endpoint()
    def draft(self):
        ws = self._ws()
        base = ws.baseline_table()
        d = ws.draft()
        return {'records': _tagged(base, d['records']), 'removed_factory': d.get('removed_factory', []),
                'modified': d.get('modified', False), 'factory_unlocked': bool(self._settings().get('factory_unlocked')),
                **ws.check_draft()}

    @endpoint(mutating=True)
    def draft_edit(self, op, kind, record=None, new=None):
        """op: 'add', 'remove', 'replace', 'split' (a cluster into pixels)."""
        ws = self._ws()
        if kind not in blemish.KINDS:
            raise MenderError('app.argument', detail=kind)
        base = blemish.records(ws.baseline_table())
        d = ws.draft()
        recs, removed = blemish.records(d['records']), list(d.get('removed_factory', []))
        unlocked = bool(self._settings().get('factory_unlocked'))

        def take_out(r):
            if r not in recs[kind]:
                raise MenderError('app.argument', detail='record not in the draft')
            if r in base[kind]:
                if not unlocked:
                    raise MenderError('app.factory_locked')
                removed.append({'kind': kind, 'record': r})
            recs[kind].remove(r)

        if op == 'add':
            if kind == 'clusters' and isinstance(new, dict) and 'points' in new:
                new = blemish.cluster([tuple(p) for p in new['points']])
            recs[kind].append(new)
        elif op == 'remove':
            take_out(record)
        elif op == 'replace':
            take_out(record)
            recs[kind].append(new)
        elif op == 'split' and kind == 'clusters':
            take_out(record)
            recs['pixels'] += [{'x': x, 'y': y} for x, y in blemish.cluster_points(record)]
        else:
            raise MenderError('app.argument', detail=op)
        bad = [p for p in blemish.validate({kind: recs[kind]}) if p['code'] in ('table.fields', 'table.value', 'table.unknown_keys')]
        if bad:
            raise MenderError(bad[0]['code'], **bad[0]['params'])
        ws.set_draft(recs, removed, note=f'{op} {kind}')
        return self.draft.__wrapped__(self)

    @endpoint(mutating=True)
    def draft_reset(self):
        self._ws().reset_draft()
        return self.draft.__wrapped__(self)

    @endpoint(mutating=True)
    def draft_import(self, path):
        with open(path, encoding='utf-8') as f:
            tab = json.load(f)
        tab = blemish.records(tab.get('records', tab))
        self._ws().set_draft(tab, note=f'import {os.path.basename(path)}')
        return self.draft.__wrapped__(self)

    @endpoint()
    def draft_export(self):
        ws = self._ws()
        path = os.path.join(ws.path, f'draft-export-{os.urandom(3).hex()}.json')
        write_json(path, {'records': ws.draft()['records']})
        return {'path': path}

    # ------------------------------------------------------------ packages
    @endpoint(mutating=True)
    def build_package(self, expert=False):
        ws = self._ws()
        if not expert:
            ws.require('package')
        method = ws.state().get('method')
        if method not in ('sd', 'usb'):
            raise MenderError('ws.step_locked', step=1, reason='no write method chosen')
        return {'package': ws.build_package(method), **self._summary()}

    @endpoint()
    def export_package(self):
        """Copy the current package (without any command file) to an export folder in the workspace."""
        ws = self._ws()
        m = ws.package()
        if not m:
            raise MenderError('ws.step_locked', step=5, reason='no package')
        src = os.path.join(ws.path, 'packages', m[0]['id'])
        dst = os.path.join(ws.path, 'exports', m[0]['id'])
        if not os.path.exists(dst):
            shutil.copytree(src, dst)
        return {'path': dst}

    # ------------------------------------------------------------ USB
    def _session(self):
        t = self._transport()
        try:
            return ptp.Session(t).open(), t
        except BaseException:
            t.close()
            raise

    @endpoint()
    def usb_status(self):
        s, t = self._session()
        try:
            return {'camera': usb.identify(s)}
        finally:
            s.close()
            t.close()

    @endpoint(mutating=True)
    def usb_write(self, confirm, expert=False):
        ws = self._ws()
        if not expert:
            ws.require('write')
        m, data, table = self._current_package(ws)
        if m['method'] != 'usb':
            raise MenderError('app.argument', detail='the package is for the SD card')
        if sdcard.confirm_code(confirm) != sdcard.confirm_code(self._confirm_key(ws)):
            raise MenderError('sd.confirm')
        s, t = self._session()
        try:
            facts = usb.write(s, data, table, ws.known_ccddata(), ws.state().get('body_serial'))
        except MenderError as e:
            if e.code in ('usb.uncertain', 'usb.readback'):     # the data were sent: record it, so that it can be verified
                ws.record_write(m['id'], 'usb', confirmed=False, error=e.as_dict())
            elif e.code == 'usb.response':
                ws.audit.add('usb_write_failed', package=m['id'], error=e.as_dict())
            raise
        finally:
            s.close()
            t.close()
        if not ws.state().get('body_serial') and facts.get('serial'):
            ws.update(body_serial=facts['serial'])
        entry = ws.record_write(m['id'], 'usb', confirmed=True, camera={k: facts[k] for k in ('model', 'version', 'serial')})
        return {'camera': facts, 'write': entry, **self._summary()}

    @endpoint(mutating=True)
    def usb_verify(self):
        ws = self._ws()
        last = (ws.state().get('written') or [None])[-1]
        if not last or last['method'] != 'usb':
            raise MenderError('app.argument', detail='nothing was written over USB')
        m, data, table = ws.package(last['package'])
        s, t = self._session()
        try:
            r = usb.verify_after_restart(s, data, table)
        finally:
            s.close()
            t.close()
        ws.record_verify(r['ok'], 'usb read back after restart')
        return {'result': r, **self._summary()}

    # ------------------------------------------------------------ expert views
    @endpoint()
    def chip_info(self, sha=None):
        ws = self._ws()
        data = ws.backup_data(sha) if sha else ws.baseline()
        c = chip.Chip(data)
        inner = [{'name': n, 'size': len(b), 'sha256': hashlib.sha256(b).hexdigest()} for n, b in pwad.members(c.ccddata)]
        return {'items': c.summary(), 'ccddata': inner, 'identity': c.identity(), 'sha256': c.sha256, 'crc_ok': True}

    def _table_of(self, source):
        ws = self._ws()
        if source == 'baseline':
            return ws.baseline_table()
        if source == 'draft':
            return ws.draft()['records']
        kind, _, ref = source.partition(':')
        if kind == 'backup':
            return blemish.parse(chip.Chip(ws.backup_data(ref)).blemish)
        if kind == 'package':
            return blemish.parse(ws.package(ref)[2])
        raise MenderError('app.argument', detail=source)

    @endpoint()
    def compare(self, a, b):
        ta, tb = blemish.records(self._table_of(a)), blemish.records(self._table_of(b))
        out = {}
        for kind in blemish.KINDS:
            out[kind] = {'only_a': [r for r in ta[kind] if r not in tb[kind]], 'only_b': [r for r in tb[kind] if r not in ta[kind]],
                         'both': len([r for r in ta[kind] if r in tb[kind]])}
        packages = sorted(os.listdir(os.path.join(self._ws().path, 'packages')))
        return {'diff': out, 'sources': ['baseline', 'draft'] + [f"backup:{x['sha256']}" for x in self._ws().backups()]
                + [f'package:{p}' for p in packages]}

    @endpoint()
    def audit(self, last=200):
        return {'entries': self._ws().audit.entries(last)}

    @endpoint()
    def detection_points(self):
        """Defects found in the frames, in sensor coordinates, for the overlay of the sensor map."""
        det = self._ws().detection() or {}
        pts = [[x + blemish.DNG_X, y + blemish.DNG_Y] for x, y in det.get('pixels', [])]
        for c in det.get('clusters', []):
            pts += [[x + blemish.DNG_X, y + blemish.DNG_Y] for x, y in c['pixels']]
        return {'points': pts[:20000]}

    @endpoint()
    def preview(self, x, y, size=24):
        """A piece of the mean dark frame around sensor (x, y), and an ESTIMATE of how the camera corrects it:
        each defect pixel replaced by the median of the healthy pixels of the same colour two pixels away."""
        ws = self._ws()
        fr = (ws.state().get('frames') or {}).get('dark') or []
        if not fr:
            return {'available': False}
        key = tuple(fr)
        if not self._mean or self._mean[0] != key:
            total = None
            for p in fr:
                img = RawImage(p)
                a = img.cfa.astype(np.float32) - img.black
                total = a if total is None else total + a
            self._mean = (key, total / len(fr))
        mean = self._mean[1]
        size = max(8, min(int(size), 64))
        dx, dy = int(x) - blemish.DNG_X - size // 2, int(y) - blemish.DNG_Y - size // 2
        dx, dy = max(0, min(dx, mean.shape[1] - size)), max(0, min(dy, mean.shape[0] - size))
        before = mean[dy:dy + size, dx:dx + size].copy()
        bad = np.zeros_like(before, bool)
        sx, sy = dx + blemish.DNG_X, dy + blemish.DNG_Y
        for px, py in blemish.covered_points(ws.draft()['records']):
            if sx <= px < sx + size and sy <= py < sy + size:
                bad[py - sy, px - sx] = True
        after = before.copy()
        for j, i in zip(*np.nonzero(bad)):
            vals = [before[j + v, i + u] for u, v in ((-2, 0), (2, 0), (0, -2), (0, 2), (-2, -2), (2, 2), (-2, 2), (2, -2))
                    if 0 <= j + v < size and 0 <= i + u < size and not bad[j + v, i + u]]
            if vals:
                after[j, i] = float(np.median(vals))
        lo, hi = np.percentile(before, 1), max(np.percentile(before, 99.5), np.percentile(before, 1) + 1)
        scale = lambda a: np.clip((a - lo) / (hi - lo) * 255, 0, 255).astype(int).tolist()
        return {'available': True, 'x': sx, 'y': sy, 'size': size, 'before': scale(before), 'after': scale(after),
                'defects': bad.astype(int).tolist(), 'estimate': True}
