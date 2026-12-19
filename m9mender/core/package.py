"""Write packages: the camera's backup plus the draft table -> what is written to the camera, checked before it is offered.

SD card: a complete new chip image (EEPROM.BIN), written by the camera with `ep e 0 0` + `ep l 0 0`.
USB:     a new CCDDATA archive, sent with PTP operation 0x9109, type 5 / subtype 7; the camera rebuilds the chip itself.
"""
import hashlib
import time

from ..errors import MenderError, problem
from . import blemish, chip, pwad

# Camera models and firmware versions whose code for the defect table was compared and found the same.
SUPPORTED_FIRMWARE = ('1.202', '1.210', '1.216')
PTP_MODEL = 'M9 Digital Camera'         # what the M9, M9-P and M-E (same firmware) report over USB


def dng_model_supported(model: str) -> bool:
    """M9, M9-P, M-E (Typ 220).  Not the M Monochrom, whose firmware has not been analysed."""
    m = (model or '').lower()
    return 'monochrom' not in m and ('m9' in m or 'm-e' in m or 'm e' in m)


def check_baseline(data: bytes) -> dict:
    """Everything a backup must pass before anything is built on it.  Returns facts for display; raises MenderError."""
    c = chip.Chip(data)
    table = c.blemish
    tab = blemish.check_roundtrip(table)
    ccd = c.ccddata
    if pwad.build(pwad.members(ccd)) != ccd:
        # not fatal: replace() keeps the layout, but say so
        layout = 'nonstandard'
    else:
        layout = 'standard'
    problems = blemish.validate(tab)
    return {'chip': c, 'table': tab, 'identity': c.identity(), 'sha256': c.sha256, 'ccddata_layout': layout,
            'table_problems': problems, 'items': c.summary()}


def draft_problems(base_tab: dict, draft: dict, allow_removed=()) -> list:
    """All problems of a draft table: firmware limits, and factory records it would no longer cover.
    allow_removed: factory records ({'kind', 'record'}) the user unlocked and removed on purpose."""
    out = blemish.validate(draft)
    allowed = [(a['kind'], a['record']) for a in allow_removed]
    for kind, r in blemish.uncovered(base_tab, draft):
        if (kind, r) not in allowed:
            out.append(problem('table.uncovered', kind=kind, record=r))
    return out


def build(baseline: bytes, draft: dict, method: str, allow_removed=(), created=None) -> dict:
    """Make and check a write package.  method: 'sd' or 'usb'.

    Returns {'method', 'table', 'data', 'name', 'sha256', 'baseline_sha256', 'checks': [...]}; data is the new chip
    image (sd) or the new CCDDATA archive (usb).  Raises MenderError if any check fails."""
    facts = check_baseline(baseline)
    c, base_tab = facts['chip'], facts['table']
    bad = draft_problems(base_tab, draft, allow_removed)
    if bad:
        raise MenderError('table.cannot_store', detail='; '.join(p['text'] for p in bad[:10]))
    table = blemish.build(blemish.records(draft), created=int(created if created is not None else time.time()),
                          header=c.blemish)
    checks = ['table_limits', 'factory_covered']
    if method == 'sd':
        data = chip.replace_blemish(c, table)
        verify_sd(c, data, table)
        name = 'EEPROM.BIN'
        checks += ['chip_crc', 'only_blemish_changed', 'table_roundtrip']
    elif method == 'usb':
        data = chip.replace_blemish_in_ccddata(c.ccddata, table)
        verify_ccddata(c.ccddata, data, table)
        name = 'CCDDATA.pwad'
        checks += ['only_blemish_changed', 'table_roundtrip']
    else:
        raise ValueError(method)
    same = blemish.records(blemish.parse(table)) == blemish.records(base_tab)
    return {'method': method, 'table': table, 'data': data, 'name': name,
            'sha256': hashlib.sha256(data).hexdigest(), 'table_sha256': hashlib.sha256(table).hexdigest(),
            'baseline_sha256': c.sha256, 'checks': checks,
            'warnings': blemish.warnings(draft) + ([problem('warn.no_change')] if same else [])}


def verify_sd(base: chip.Chip, new: bytes, table: bytes):
    """The new chip image is complete, its CRC right, and it differs from the backup only in the defect table."""
    n = chip.Chip(new)          # size, PWAD, CRC, directory
    if [e[0] for e in n.entries] != [e[0] for e in base.entries]:
        raise MenderError('package.changed_other', name='directory')
    for name in chip.differences(base.data[:-4], new[:-4]):
        if name != chip.CCDDATA:
            raise MenderError('package.changed_other', name=name)
    verify_ccddata(base.ccddata, n.ccddata, table)
    head = 12 + 16 * len(base.entries)
    if new[head:chip.DATA_START] != base.data[head:chip.DATA_START]:
        raise MenderError('package.changed_other', name='space before the data')


def verify_ccddata(old: bytes, new: bytes, table: bytes):
    if [n for n, _ in pwad.members(new)] != [n for n, _ in pwad.members(old)]:
        raise MenderError('package.changed_other', name='CCDDATA directory')
    for name in chip.differences(old, new):
        if name != chip.BLEMISH:
            raise MenderError('package.changed_other', name=f'CCDDATA/{name}')
    if dict(pwad.members(new))[chip.BLEMISH] != table:
        raise MenderError('package.mismatch')
    tab = blemish.check_roundtrip(table)
    if blemish.validate(tab):
        raise MenderError('package.mismatch')
