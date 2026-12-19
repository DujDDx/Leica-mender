"""The calibration chip on the sensor board: a 256 KB serial flash (M25P20 class).

The camera writes a copy of it to the SD card with the debug command `ep s 0 0` (EEPROM.BIN) and writes such a file back
with `ep e 0 0` followed by `ep l 0 0`.  The chip and the camera's internal partition `ccddata` have the same format:

    a PWAD archive, data from offset 0xFFC, every member on a 4-byte boundary,
    the camera's CRC-32 (the usual one without the final inversion) of the first 262140 bytes in the last 4 bytes.

Items: GAINOFS, COLBAL, CCDDATA (itself a PWAD with CREATE, BLEMISH, WREF, LIN, ...), CCDBNR, CCDNR, AWBCALI, DULOUTP.
Most of them exist only in this one camera.  BLEMISH is the defect table (blemish.py).
"""
import hashlib
import struct
import zlib

from ..errors import MenderError
from . import pwad

SIZE = 0x40000
DATA_START = 0xFFC
CCDDATA, BLEMISH = 'CCDDATA', 'BLEMISH'
KNOWN_ITEMS = ('GAINOFS', 'COLBAL', 'CCDDATA', 'CCDBNR', 'CCDNR', 'AWBCALI', 'DULOUTP')


def crc(data: bytes) -> int:
    return zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF


def with_crc(body: bytes) -> bytes:
    if len(body) != SIZE - 4:
        raise ValueError('chip body must have 262140 bytes')
    return bytes(body) + struct.pack('<I', crc(body))


class Chip:
    """A complete, undamaged copy of the chip.  Raises MenderError if it is not one."""

    def __init__(self, data: bytes):
        data = bytes(data)
        if len(data) != SIZE:
            raise MenderError('chip.size', size=len(data))
        if data == data[:1] * SIZE:
            raise MenderError('chip.empty')
        if data[:4] != b'PWAD':
            raise MenderError('chip.not_pwad')
        if crc(data[:-4]) != struct.unpack('<I', data[-4:])[0]:
            raise MenderError('chip.crc')
        count, directory = struct.unpack_from('<II', data, 4)
        if directory != 12 or not 0 < count <= 64:
            raise MenderError('chip.directory')
        self.data = data
        self.entries = pwad.entries(data[:-4])
        self.items = dict(pwad.members(data[:-4]))

    @property
    def sha256(self):
        return hashlib.sha256(self.data).hexdigest()

    @property
    def ccddata(self) -> bytes:
        cd = self.items.get(CCDDATA, b'')
        if not pwad.is_pwad(cd):
            raise MenderError('chip.no_ccddata')
        return cd

    @property
    def blemish(self) -> bytes:
        found = dict(pwad.members(self.ccddata)).get(BLEMISH)
        if found is None:
            raise MenderError('chip.no_blemish')
        return found

    def identity(self) -> dict:
        """Serial numbers of the CCD and of the sensor board, as far as the chip has them."""
        def text(name):
            raw = self.items.get(name, b'').split(b'\0', 1)[0]
            return raw.decode('ascii', 'replace').strip() if raw else ''
        ccd, board = text('CCDNR'), text('CCDBNR')
        key = ccd or board or 'chip-' + hashlib.sha256(self.items.get('GAINOFS', b'') + self.items.get('COLBAL', b'')).hexdigest()[:10]
        return {'ccd': ccd, 'board': board, 'key': key}

    def summary(self) -> list:
        """[{name, offset, size, sha256}] for display."""
        return [{'name': n, 'offset': o, 'size': s, 'sha256': hashlib.sha256(self.data[o:o + s]).hexdigest()}
                for n, o, s in self.entries]


def replace_blemish(chip: Chip, table: bytes) -> bytes:
    """New chip contents: the backup with only the defect table replaced.  Members behind CCDDATA move; nothing else changes."""
    ccd = replace_blemish_in_ccddata(chip.ccddata, table)
    body = pwad.replace(chip.data[:-4], CCDDATA, ccd, fixed_size=SIZE - 4)
    return with_crc(body)


def replace_blemish_in_ccddata(ccddata: bytes, table: bytes) -> bytes:
    return pwad.replace(ccddata, BLEMISH, table)


def differences(old: bytes, new: bytes) -> list:
    """Names of items whose contents differ between two archives (also added or missing ones)."""
    a, b = dict(pwad.members(old)), dict(pwad.members(new))
    return sorted(n for n in set(a) | set(b) if a.get(n) != b.get(n))
