"""The strict USB procedure (direct write to the camera body).

1. A checked full backup of the chip must exist (USB cannot read most calibration items, only the card can restore them).
2. The camera must be a supported model and firmware, and the same camera as the workspace (serial number, if known).
3. The CCDDATA archive in the camera must be one this workspace knows: the backup's, or one it wrote itself.
4. Only then the new archive is sent (type 5/7, the one allowed write), and read back.
5. After the camera was switched off and on, it is read back again (verify_after_restart).
A failed step never leads to a second write attempt: the way back is the SD-card rollback with the backup.
"""
from ..core import package
from ..errors import MenderError
from . import ptp


def identify(session) -> dict:
    info = session.device_info()
    supported = info['model'] == package.PTP_MODEL and info['version'] in package.SUPPORTED_FIRMWARE
    return {**{k: info[k] for k in ('manufacturer', 'model', 'version', 'serial')}, 'supported': supported,
            'can_write': supported and ptp.VENDOR_WRITE in info['operations'] and ptp.VENDOR_READ in info['operations']}


def preflight(session, known_ccddata, body_serial=None) -> dict:
    """Everything that must hold before a write.  Returns the camera facts; raises MenderError."""
    cam = identify(session)
    if not cam['can_write']:
        raise MenderError('camera.unsupported', model=cam['model'], version=cam['version'])
    if body_serial and cam['serial'] and cam['serial'] != body_serial:
        raise MenderError('camera.wrong', detail=f"serial {cam['serial']}, workspace {body_serial}")
    ccd, table = session.read_ccddata()
    if ccd not in known_ccddata:
        raise MenderError('usb.baseline')
    return {**cam, 'ccddata_matches': True, 'table_in_use': len(table)}


def write(session, new_ccddata: bytes, table: bytes, known_ccddata, body_serial=None, progress=None) -> dict:
    say = progress or (lambda *a: None)
    facts = preflight(session, known_ccddata, body_serial)
    say('preflight', facts)
    session.write_ccddata(new_ccddata)
    say('written', {'bytes': len(new_ccddata)})
    try:
        ccd, in_use = session.read_ccddata()
    except Exception as e:
        raise MenderError('usb.uncertain', detail=str(e)) from e
    if ccd != new_ccddata or in_use != table:
        raise MenderError('usb.readback')
    say('readback', {'ok': True})
    return {**facts, 'readback': True}


def verify_after_restart(session, new_ccddata: bytes, table: bytes) -> dict:
    cam = identify(session)
    ccd, in_use = session.read_ccddata()
    return {**cam, 'ok': ccd == new_ccddata and in_use == table}
