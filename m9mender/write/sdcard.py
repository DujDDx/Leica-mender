"""The strict SD-card procedure.

The camera runs \\M9DbgCmd.ini from the card every time the card is mounted, at every start.  `ep e 0 0` erases the
calibration chip even if EEPROM.BIN is missing or incomplete.  So:

1. Our files from earlier runs are moved away first, the command file before anything else.
2. The data file is written under a temporary name, flushed to the card, and only then renamed.
3. The command file is written last, the same way.  At any moment the card holds either no command file, or a command
   file together with complete data.
4. The card is unmounted and mounted again, so that nothing comes from the system's cache, and both files are read back
   without the cache and compared with what was meant to be written.  If anything differs, the command file is removed.
5. Files the system made beside ours (._EEPROM.BIN and the like) are removed.  Then the card is ejected through the system.
6. After the camera has run the card, collect() removes the command file at once, so that it does not run again.

The command files are fixed; nothing typed by the user goes into them.  `ep s` (backup) is never in the same file as
`ep e` / `ep l`, because it would overwrite EEPROM.BIN.  `song` comes last: when the tune plays, the camera is done.
"""
import hashlib
import os
import time

from ..core import chip
from ..errors import MenderError, problem

INI, DATA = 'M9DBGCMD.INI', 'EEPROM.BIN'
INI_TMP, DATA_TMP = 'M9DBGCMD.TMP', 'EEPROM.TMP'
OLD = 'M9M_OLD'
OURS = (INI, DATA, INI_TMP, DATA_TMP)
MAX_SIZE = 32 * 2 ** 30
COMMANDS = {'backup': ['ep s 0 0'], 'write': ['ep e 0 0', 'ep l 0 0'], 'rollback': ['ep e 0 0', 'ep l 0 0']}


def ini_text(kind, song=True) -> bytes:
    lines = COMMANDS[kind] + (['song'] if song else [])
    return ''.join(line + '\r\n' for line in lines).encode('ascii')


def kind_of_ini(data: bytes):
    """Which of our command files this is ('backup', 'write'), or None."""
    lines = [line.strip() for line in data.decode('ascii', 'replace').splitlines() if line.strip()]
    lines = [line for line in lines if line != 'song']
    if lines == COMMANDS['backup']:
        return 'backup'
    if lines == COMMANDS['write']:
        return 'write'
    return None


def problems(vol) -> list:
    out = []
    if vol.system:
        out.append(problem('sd.system'))
    if not vol.removable:
        out.append(problem('sd.not_removable'))
    if not (vol.filesystem or '').upper().startswith('FAT'):
        out.append(problem('sd.filesystem', fs=vol.filesystem or '?'))
    if vol.partitions is not None and vol.partitions != 1:
        out.append(problem('sd.partitions', n=vol.partitions))
    if vol.size > MAX_SIZE:
        out.append(problem('sd.capacity', gb=round(vol.size / 1e9)))
    if vol.readonly:
        out.append(problem('sd.readonly'))
    return out


def confirm_code(key):
    """The last 4 letters or digits of a serial number: what the user types to confirm a write."""
    return ''.join(c for c in (key or '').upper() if c.isalnum())[-4:]


def label_for(kind, key=''):
    tail = ''.join(c for c in key.upper() if c.isalnum())[-5:]
    return {'backup': 'M9BACKUP', 'write': f'M9W{tail}', 'rollback': f'M9R{tail}'}[kind][:11]


def _find(folder, name):
    """Actual name of a file in the card's root, compared without case (FAT ignores case)."""
    for n in os.listdir(folder):
        if n.upper() == name.upper():
            return n
    return None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class Run:
    """One run of the procedure, with a log of its steps for the user interface and the audit log."""

    def __init__(self, backend, vol, progress=None):
        self.backend, self.vol, self.progress, self.steps = backend, vol, progress, []

    def step(self, name, **details):
        self.steps.append({'step': name, 'time': time.strftime('%H:%M:%S'), **details})
        if self.progress:
            self.progress(name, details)

    def move_ours_away(self):
        """Move our files from earlier runs into M9M_OLD/<time>/, the command file first."""
        root, moved = self.vol.path, []
        target = os.path.join(root, OLD, time.strftime('%Y%m%d%H%M%S'))
        for name in OURS:
            found = _find(root, name)
            if found:
                os.makedirs(target, exist_ok=True)
                os.replace(os.path.join(root, found), os.path.join(target, found))
                self.backend.sync_dir(root)
                moved.append(found)
        self.step('clear', moved=moved)

    def write_file(self, name, tmp, data):
        root = self.vol.path
        with open(os.path.join(root, tmp), 'xb') as f:
            f.write(data)
            self.backend.sync_file(f)
        os.replace(os.path.join(root, tmp), os.path.join(root, name))
        self.backend.sync_dir(root)
        self.step('write', file=name, bytes=len(data), sha256=_sha(data))

    def remove(self, name):
        found = _find(self.vol.path, name)
        if found:
            os.remove(os.path.join(self.vol.path, found))
            self.backend.sync_dir(self.vol.path)
        return bool(found)

    def remount(self):
        if self.backend.remount_required:
            self.vol = self.backend.remount(self.vol)
            self.step('remount', path=self.vol.path)

    def read(self, name):
        found = _find(self.vol.path, name)
        if not found:
            return None
        return self.backend.read_uncached(os.path.join(self.vol.path, found))

    def clean_junk(self, names):
        removed = []
        for p in self.backend.junk(self.vol, names):
            os.remove(p)
            removed.append(os.path.basename(p))
        if removed:
            self.backend.sync_dir(self.vol.path)
        self.step('junk', removed=removed)

    def eject(self):
        try:
            self.backend.eject(self.vol)
            self.step('eject', ok=True)
            return True
        except (MenderError, OSError) as e:
            self.step('eject', ok=False, error=str(e))
            return False


def prepare(backend, vol, kind, data=None, identity_key='', confirm=None, song=True, label=True, eject=True, progress=None,
            confirm_key=None):
    """Make a backup card (kind 'backup') or a write card ('write', 'rollback': data = the complete chip image).

    For 'write' and 'rollback', confirm must be the last 4 letters or digits of confirm_key (the body serial number if known,
    else the CCD serial number; default identity_key).
    Returns a report; raises MenderError if the card is not suitable or the files could not be written correctly."""
    if kind not in COMMANDS:
        raise ValueError(kind)
    if kind == 'backup':
        if data is not None:
            raise ValueError('a backup card carries no data')
    else:
        chip.Chip(data)         # never a card with an incomplete or damaged image
        code = confirm_code(confirm_key or identity_key)
        if not code or confirm_code(confirm) != code:
            raise MenderError('sd.confirm')
    bad = problems(vol)
    if bad:
        raise MenderError(bad[0]['code'], **bad[0]['params'])
    run = Run(backend, vol, progress)
    ini = ini_text(kind, song)
    run.move_ours_away()
    backend.prepare_volume(run.vol)
    if data is not None:
        run.write_file(DATA, DATA_TMP, data)
    expected = {INI: ini, **({DATA: data} if data is not None else {})}
    try:
        run.write_file(INI, INI_TMP, ini)       # last
        run.remount()
        for name, want in expected.items():
            got = run.read(name)
            if got is None:
                raise MenderError('sd.missing', name=name)
            if got != want:
                raise MenderError('sd.readback', name=name)
            run.step('verify', file=name, sha256=_sha(got))
        if kind == 'backup' and _find(run.vol.path, DATA):
            raise MenderError('sd.unexpected', names=DATA)
        left = [n for n in (INI_TMP, DATA_TMP) if _find(run.vol.path, n)]
        if left:
            raise MenderError('sd.unexpected', names=', '.join(left))
        run.clean_junk(list(OURS))
    except BaseException as e:
        try:
            run.remove(INI)             # never leave a command file that was not checked
            run.step('undo', removed=INI)
        except OSError as undo:         # the card is gone or unmounted: only the user can deal with it now
            run.step('undo', failed=str(undo))
            if isinstance(e, Exception):
                raise MenderError('sd.undo', detail=str(e)) from e
        raise
    labelled = False
    if label:
        labelled = backend.set_label(run.vol, label_for(kind, identity_key))
        run.step('label', ok=bool(labelled))
    ejected = run.eject() if eject else False
    return {'kind': kind, 'files': {n: _sha(d) for n, d in expected.items()}, 'ejected': ejected,
            'label': label_for(kind, identity_key) if labelled else None, 'steps': run.steps, 'volume': run.vol.as_dict()}


def inspect(vol) -> dict:
    """What is on a card: our command file (and which kind), EEPROM.BIN.  Read with the normal cache; for display only."""
    root = vol.path
    out = {'ini': None, 'data': None}
    found = _find(root, INI)
    if found:
        with open(os.path.join(root, found), 'rb') as f:
            out['ini'] = kind_of_ini(f.read()) or 'other'
    found = _find(root, DATA)
    if found:
        out['data'] = os.path.getsize(os.path.join(root, found))
    return out


def collect(backend, vol, expected=None, eject=True, progress=None) -> dict:
    """After the camera has run the card: remove the command file at once, then take what the camera left.

    expected=None: a backup card; returns the chip copy the camera wrote ('data'), checked.
    expected=bytes: a write card; the image on the card is compared with it (it should not have changed).

    The command file tells which card this is.  Another card is refused and left as it is: a write card holds the
    expected data itself, so taking it for a backup card would "verify" a camera that was never read."""
    run = Run(backend, vol, progress)
    ini = run.read(INI)
    kind = kind_of_ini(ini) if ini is not None else None
    if expected is None and kind != 'backup':
        raise MenderError('sd.not_backup_card')
    if expected is not None and ini is not None and kind != 'write':
        raise MenderError('sd.not_write_card')
    removed = run.remove(INI)
    run.step('remove_ini', removed=removed, kind=kind)
    data = run.read(DATA)
    result = {'kind': kind, 'ini_removed': removed, 'steps': run.steps}
    if expected is None:
        if data is None:
            raise MenderError('sd.no_backup')
        result['data'] = data
        result['sha256'] = _sha(data)
        try:
            c = chip.Chip(data)
            result.update(ok=True, identity=c.identity())
        except MenderError as e:
            result.update(ok=False, error=e.as_dict())
    else:
        result['ok'] = data == expected
    # leave the card clean: the camera's or our EEPROM.BIN goes to M9M_OLD as well
    run.move_ours_away()
    result['ejected'] = run.eject() if eject else False
    return result
