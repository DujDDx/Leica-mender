
"""A made-up M9 sensor with known defects, for testing the tools without a camera (used by the tests).

ASSUMPTIONS, not measurements of a real M9: the levels, the noise, how the defects look, the colour pattern, and that the
DNG is the part of the sensor described in blemish.py.  A test with these images cannot confirm any of them.
"""
import struct

import numpy as np

from m9mender.core.blemish import DNG_H, DNG_W, DNG_X, DNG_Y, SENSOR_H, SENSOR_W

WHITE = 16383
BLACK = 64
DN_PER_ELECTRON = 0.27      # 14 bits for about 60000 electrons
READ_NOISE = 6.0            # DN
COLOURS = {'R': 0.45, 'G': 1.0, 'B': 0.6}       # response to white light
PATTERN = ('RG', 'GB')


class Sensor:
    """defects: list of dicts with 'points' (array of x, y in sensor coordinates), and what is wrong there:
    'gain' (1 = healthy), 'dark' (additional signal per second, DN), 'offset' (additional signal in every picture, DN)"""

    def __init__(self, defects):
        self.gain = np.ones((SENSOR_H, SENSOR_W), np.float32)
        self.dark = np.zeros_like(self.gain)
        self.offset = np.zeros_like(self.gain)
        self.bad = np.zeros(self.gain.shape, bool)
        for d in defects:
            x, y = np.asarray(d['points']).T
            self.gain[y, x] *= d.get('gain', 1)
            self.dark[y, x] += d.get('dark', 0)
            self.offset[y, x] += d.get('offset', 0)
            self.bad[y, x] = True

    def expose(self, light, seconds, rng):
        """light: healthy signal without noise, DN above black.  Returns the raw picture, and the same one without defects."""
        shot = rng.standard_normal(light.shape, np.float32)
        read = rng.standard_normal(light.shape, np.float32) * READ_NOISE + BLACK

        def digitize(signal):
            return np.clip(np.rint(signal + shot * np.sqrt(signal * DN_PER_ELECTRON) + read), 0, WHITE).astype('<u2')
        return digitize(light * self.gain + self.dark * seconds + self.offset), digitize(light)


def mosaic(rgb):
    """rgb: dict of R, G, B pictures (or numbers) -> what the pixels behind the colour filters see."""
    out = np.empty((SENSOR_H, SENSOR_W), np.float32)
    for y in (0, 1):
        for x in (0, 1):
            c = rgb[PATTERN[y][x]]
            out[y::2, x::2] = c[y::2, x::2] if isinstance(c, np.ndarray) else c
    return out


def flat(level):
    """White wall with the darker corners of a wide-angle lens."""
    y, x = np.ogrid[:SENSOR_H, :SENSOR_W]
    r2 = ((x - SENSOR_W / 2) ** 2 + (y - SENSOR_H / 2) ** 2) / ((SENSOR_W ** 2 + SENSOR_H ** 2) / 4)
    shade = (level * (1 - 0.55 * r2)).astype(np.float32)
    return mosaic({c: shade * k for c, k in COLOURS.items()})


def scene():
    """A picture with smooth areas, coloured shapes, hard edges and fine stripes."""
    y, x = np.mgrid[:SENSOR_H, :SENSOR_W].astype(np.float32)
    sky = 5200 - 0.9 * y
    rgb = {'R': sky * .75, 'G': sky * .95, 'B': sky * 1.2}
    wall = y > 1900 + .12 * x
    for c, k in (('R', 3600), ('G', 2500), ('B', 1500)):
        rgb[c] = np.where(wall, k + 350 * np.sin(x / 37) * np.sin(y / 29), rgb[c])
    disc = (x - 1500) ** 2 + (y - 1200) ** 2 < 700 ** 2
    for c, k in (('R', 7000), ('G', 1400), ('B', 1100)):
        rgb[c] = np.where(disc, k - .5 * (x - 1500), rgb[c])
    stripes = (x > 3600) & (x < 4700) & (y > 600) & (y < 1700)
    for c in rgb:
        rgb[c] = np.where(stripes, np.where((x + .35 * y) % 24 < 12, 600, 6500), rgb[c]).astype(np.float32)
    return mosaic({c: rgb[c] * k for c, k in COLOURS.items()})


def crop(picture):
    return picture[DNG_Y:DNG_Y + DNG_H, DNG_X:DNG_X + DNG_W]


def write_dng(path, picture, compressed=False):
    """Raw sensor picture -> a DNG as small as dngraw.py accepts.  compressed: 8 bits with a square-root curve."""
    a = crop(picture)
    extra = []
    if compressed:
        curve = np.rint(np.arange(256) ** 2 * (WHITE / 255 ** 2)).astype('<u2')
        # nearest entry of the curve
        a = np.searchsorted((curve[1:].astype(np.float32) + curve[:-1]) / 2, a).astype(np.uint8)
        extra = [(50712, 3, curve.tolist())]
    data = a.tobytes()
    tags = [(254, 4, [0]), (256, 4, [DNG_W]), (257, 4, [DNG_H]), (258, 3, [8 if compressed else 16]), (259, 3, [1]),
            (262, 3, [32803]), (271, 2, b'simulated\0'), (272, 2, b'M9 (simulated)\0'), (273, 4, [8]), (277, 3, [1]),
            (278, 4, [DNG_H]), (279, 4, [len(data)]), (33421, 3, [2, 2]),
            (33422, 1, bytes('RGB'.index(c) for row in PATTERN for c in row)), (50706, 1, bytes([1, 0, 0, 0]))] + extra + \
           [(50714, 4, [BLACK]), (50717, 4, [WHITE]), (50719, 4, [2, 2]), (50720, 4, [DNG_W - 4, DNG_H - 4])]
    at = 8 + len(data)
    pos, entries, more = at + 2 + 12 * len(tags) + 4, b'', b''
    for tag, kind, v in tags:
        raw = v if isinstance(v, bytes) else struct.pack(f"<{len(v)}{'H' if kind == 3 else 'I'}", *v)
        if len(raw) > 4:
            field = struct.pack('<I', pos + len(more))
            more += raw + bytes(len(raw) % 2)
        else:
            field = raw.ljust(4, b'\0')
        entries += struct.pack('<HHI4s', tag, kind, len(v), field)
    with open(path, 'wb') as f:
        f.write(struct.pack('<2sHI', b'II', 42, at) + data + struct.pack('<H', len(tags)) + entries + bytes(4) + more)
