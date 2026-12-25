"""One workspace per camera, in the user's documents folder:  M9 Mender/<CCD serial number>/

    backups/   every copy of the calibration chip, never overwritten; the first usable one is the baseline
    detect/    detection results
    packages/  every write package with its manifest
    draft.json the table being edited (all records, the factory ones included)
    state.json write method, imported frames, what was written and verified
    audit.log  append-only log

Every rule about what may be written is checked here or in core, never only in the user interface.
"""
import hashlib
import json
import os
import re
import stat
import sys
import time

from . import audit
from .core import blemish, chip, package
from .errors import MenderError

MIN_DARK_FRAMES = 2
STEPS = ('method', 'backup', 'frames', 'detect', 'package', 'write', 'verify')


def default_home():
    if os.environ.get('M9MENDER_HOME'):
        return os.environ['M9MENDER_HOME']
    docs = os.path.join(os.path.expanduser('~'), 'Documents')
    return os.path.join(docs if os.path.isdir(docs) else os.path.expanduser('~'), 'M9 Mender')


def safe_name(text):
    return re.sub(r'[^A-Za-z0-9._-]+', '_', text).strip('._') or 'camera'


def stamp():
    return time.strftime('%Y%m%d-%H%M%S')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_new(path, data: bytes, readonly=False):
    """Create a file that must not exist yet, and make sure it is on disk."""
    with open(path, 'xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if readonly:
        os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


def write_json(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding='utf-8') as f:
        return json.load(f)


class Workspace:
    def __init__(self, path):
        self.path = path
        for d in ('backups', 'detect', 'packages'):
            os.makedirs(os.path.join(path, d), exist_ok=True)
        self.audit = audit.Audit(os.path.join(path, 'audit.log'))

    # ------------------------------------------------------------ finding and creating
    @staticmethod
    def list(home=None):
        home = home or default_home()
        if not os.path.isdir(home):
            return []
        out = []
        for name in sorted(os.listdir(home)):
            p = os.path.join(home, name)
            if os.path.exists(os.path.join(p, 'state.json')):
                st = read_json(os.path.join(p, 'state.json'), {})
                out.append({'id': name, 'path': p, 'identity': st.get('identity'), 'updated': st.get('updated')})
        return out

    @classmethod
    def from_backup(cls, data: bytes, source: str, home=None):
        """Workspace of the camera this chip copy belongs to (created if new), with the copy stored in it."""
        c = chip.Chip(data)         # complete and undamaged, else MenderError
        ident = c.identity()
        ws = cls(os.path.join(home or default_home(), safe_name(ident['key'])))
        st = ws.state()
        if st.get('identity') and st['identity']['key'] != ident['key']:
            raise MenderError('camera.wrong', detail=f"{st['identity']['key']} / {ident['key']}")
        result = ws.add_backup(data, source)
        return ws, result

    # ------------------------------------------------------------ state
    def state(self):
        return read_json(os.path.join(self.path, 'state.json'), {})

    def update(self, **changes):
        st = self.state()
        st.update(changes)
        st['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
        write_json(os.path.join(self.path, 'state.json'), st)
        return st

    @property
    def id(self):
        return os.path.basename(self.path)

    # ------------------------------------------------------------ backups
    def backups(self):
        return self.state().get('backups', [])

    def add_backup(self, data: bytes, source: str):
        """Store a copy of the chip.  The first one that can be used for writing becomes the baseline and never changes."""
        c = chip.Chip(data)
        digest = c.sha256
        known = [b for b in self.backups() if b['sha256'] == digest]
        try:
            facts = package.check_baseline(data)
            usable, reason = not facts['table_problems'], [p['text'] for p in facts['table_problems']]
        except MenderError as e:
            usable, reason = False, [str(e)]
        if not known:
            name = f'chip-{stamp()}-{digest[:8]}.bin'
            write_new(os.path.join(self.path, 'backups', name), data, readonly=True)
            entry = {'file': name, 'sha256': digest, 'source': source, 'time': time.strftime('%Y-%m-%d %H:%M:%S'),
                     'usable': usable, 'problems': reason}
            st = self.state()
            backups = st.get('backups', []) + [entry]
            changes = {'backups': backups, 'identity': c.identity()}
            if usable and not st.get('baseline'):
                changes['baseline'] = digest
            self.update(**changes)
            self.audit.add('backup', sha256=digest, source=source, usable=usable, file=name)
        st = self.state()
        return {'sha256': digest, 'new': not known, 'usable': usable, 'problems': reason,
                'baseline': st.get('baseline') == digest, 'same_as_baseline': st.get('baseline') == digest,
                'matches_written': digest in [w.get('sha256') for w in st.get('written', []) if w.get('method') == 'sd']}

    def backup_data(self, digest):
        for b in self.backups():
            if b['sha256'] == digest:
                with open(os.path.join(self.path, 'backups', b['file']), 'rb') as f:
                    data = f.read()
                if sha256(data) != digest:
                    raise MenderError('chip.crc')
                return data
        raise MenderError('ws.no_baseline')

    def baseline(self) -> bytes:
        digest = self.state().get('baseline')
        if not digest:
            raise MenderError('ws.no_baseline')
        return self.backup_data(digest)

    def baseline_table(self) -> dict:
        return package.check_baseline(self.baseline())['table']

    # ------------------------------------------------------------ frames and detection
    def set_frames(self, dark, flat, infos):
        self.update(frames={'dark': list(dark), 'flat': list(flat), 'info': infos}, detect=None)
        self.audit.add('frames', dark=len(dark), flat=len(flat))

    def save_detection(self, result):
        name = f'detect-{stamp()}.json'
        write_json(os.path.join(self.path, 'detect', name), result)
        self.update(detect=name)
        self.audit.add('detect', file=name, pixels=len(result['pixels']), columns=len(result['columns']) + len(result['column_segments']),
                       rows=len(result['rows']) + len(result['row_segments']), clusters=len(result['clusters']))
        return name

    def detection(self):
        name = self.state().get('detect')
        return read_json(os.path.join(self.path, 'detect', name)) if name else None

    # ------------------------------------------------------------ draft
    def draft(self) -> dict:
        d = read_json(os.path.join(self.path, 'draft.json'))
        if d is None or d.get('baseline') != self.state().get('baseline'):
            return {'baseline': self.state().get('baseline'), 'records': blemish.records(self.baseline_table()),
                    'removed_factory': [], 'modified': False}
        return d

    def set_draft(self, records, removed_factory=None, note=''):
        d = self.draft()
        d.update(records=blemish.records(records), modified=True)
        if removed_factory is not None:
            d['removed_factory'] = removed_factory
        write_json(os.path.join(self.path, 'draft.json'), d)
        self.update(package=None)
        self.audit.add('draft', note=note, counts=blemish.stats(d['records'])['counts'])
        return d

    def reset_draft(self):
        p = os.path.join(self.path, 'draft.json')
        if os.path.exists(p):
            os.replace(p, os.path.join(self.path, f'draft-{stamp()}.old.json'))
        self.update(package=None)
        self.audit.add('draft_reset')
        return self.draft()

    def check_draft(self) -> dict:
        d = self.draft()
        base = self.baseline_table()
        problems = package.draft_problems(base, d['records'], d.get('removed_factory', []))
        return {'problems': problems, 'warnings': blemish.warnings(d['records']), 'stats': blemish.stats(d['records'])}

    # ------------------------------------------------------------ packages
    def build_package(self, method):
        d = self.draft()
        p = package.build(self.baseline(), d['records'], method, d.get('removed_factory', []))
        name = f'{stamp()}-{method}-{p["sha256"][:8]}'
        folder = os.path.join(self.path, 'packages', name)
        os.makedirs(folder)
        write_new(os.path.join(folder, p['name']), p['data'], readonly=True)
        write_new(os.path.join(folder, 'BLEMISH'), p['table'], readonly=True)
        manifest = {k: v for k, v in p.items() if k not in ('data', 'table')}
        manifest.update(id=name, identity=self.state().get('identity'), counts=blemish.stats(d['records'])['counts'],
                        created=time.strftime('%Y-%m-%d %H:%M:%S'))
        write_json(os.path.join(folder, 'manifest.json'), manifest)
        self.update(package=name)
        self.audit.add('package', id=name, method=method, sha256=p['sha256'], baseline=p['baseline_sha256'])
        return manifest

    def package(self, name=None):
        """(manifest, data, table) of a package; its files are checked against the manifest."""
        name = name or self.state().get('package')
        if not name:
            return None
        folder = os.path.join(self.path, 'packages', name)
        manifest = read_json(os.path.join(folder, 'manifest.json'))
        with open(os.path.join(folder, manifest['name']), 'rb') as f:
            data = f.read()
        with open(os.path.join(folder, 'BLEMISH'), 'rb') as f:
            table = f.read()
        if sha256(data) != manifest['sha256'] or sha256(table) != manifest['table_sha256']:
            raise MenderError('package.mismatch')
        if manifest['baseline_sha256'] != self.state().get('baseline'):
            raise MenderError('package.base_mismatch')
        return manifest, data, table

    def known_ccddata(self):
        """CCDDATA archives the camera may hold now: the baseline's, and those of packages written to it."""
        out = [chip.Chip(self.baseline()).ccddata]
        for w in self.state().get('written', []):
            try:
                m, data, _ = self.package(w['package'])
            except (MenderError, OSError, TypeError):
                continue
            out.append(chip.Chip(data).ccddata if m['method'] == 'sd' else data)
        return out

    def record_write(self, package_id, method, **details):
        m, data, _ = self.package(package_id)
        entry = {'package': package_id, 'method': method, 'sha256': m['sha256'], 'time': time.strftime('%Y-%m-%d %H:%M:%S'), **details}
        self.update(written=self.state().get('written', []) + [entry], verified=None, rolled_back=None)
        self.audit.add('write', **entry)
        return entry

    def record_rollback(self, digest):
        entry = {'sha256': digest, 'time': time.strftime('%Y-%m-%d %H:%M:%S')}
        self.update(written=[], verified=None, rolled_back=entry)
        self.audit.add('rollback', **entry)

    def in_camera(self):
        """(method, data) the camera should hold after the last write or rollback; None if there was none."""
        st = self.state()
        if st.get('written'):
            m, data, _ = self.package(st['written'][-1]['package'])
            return m['method'], data
        return ('sd', self.baseline()) if st.get('rolled_back') else None

    def record_verify(self, ok, how, **details):
        entry = {'ok': ok, 'how': how, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), **details}
        self.update(verified=entry)
        self.audit.add('verify', **entry)
        return entry

    # ------------------------------------------------------------ guided steps
    def steps(self):
        """Status of the seven guided steps: [{'step', 'done', 'available'}].  A step is available when all before it are done."""
        st = self.state()
        frames = st.get('frames') or {}
        last_write = (st.get('written') or [None])[-1]
        done = {
            'method': st.get('method') in ('sd', 'usb'),
            'backup': bool(st.get('baseline')),
            'frames': len(frames.get('dark', [])) >= MIN_DARK_FRAMES,
            'detect': bool(st.get('detect')),
            'package': bool(st.get('package')) and self._package_ok(st),
            'write': bool(last_write) and last_write.get('package') == st.get('package'),
        }
        done['verify'] = done['write'] and bool(st.get('verified') and st['verified'].get('ok'))
        out, ok = [], True
        for s in STEPS:
            out.append({'step': s, 'done': done[s], 'available': ok})
            ok = ok and done[s]
        return out

    def _package_ok(self, st):
        try:
            m = self.package()[0]
        except (MenderError, OSError, TypeError, KeyError):
            return False
        return m['method'] == st.get('method')

    def require(self, step):
        for s in self.steps():
            if s['step'] == step:
                if not s['available']:
                    raise MenderError('ws.step_locked', step=STEPS.index(step) + 1, reason='an earlier step is not done')
                return
        raise ValueError(step)


def platform_name():
    return {'darwin': 'macos', 'win32': 'windows'}.get(sys.platform, 'other')
