"""Made-up calibration data in the real format (no data of any real camera)."""
from m9mender.core import blemish, chip, pwad

FACTORY = {'pixels': [{'x': 948, 'y': 1055}, {'x': 2000, 'y': 2000}],
           'columns': [{'x': 1317, 'y0': 300, 'y1': 3100}],
           'double_columns': [], 'rows': [],
           'clusters': [blemish.cluster([(1500, 1500), (1501, 1501)])]}


def table(tab=None, created=1262304000):
    return blemish.build(tab or FACTORY, created=created)


def ccddata(tab=None):
    fill = lambda n, seed: bytes((i * seed + (i >> 8)) & 0xFF for i in range(n))
    return pwad.build([('CREATE', b'2010-01-01\0\0'), ('BLEMISH', table(tab)), ('WREF', fill(302, 7)), ('LIN', fill(64, 11))])


def chip_image(tab=None, ccd='SIM0012345', board='SIMBOARD77', tail=b'\0'):
    fill = lambda n, seed: bytes((i * seed + (i >> 8)) & 0xFF for i in range(n))
    items = [('GAINOFS', fill(64, 3)), ('COLBAL', fill(0x402, 5)), ('CCDDATA', ccddata(tab)),
             ('CCDBNR', board.encode() + b'\0' * 6), ('CCDNR', ccd.encode() + b'\0' * 6), ('DULOUTP', fill(30, 9))]
    directory, body = b'', b''
    for name, data in items:
        directory += __import__('struct').pack('<II8s', chip.DATA_START + len(body), len(data), name.encode())
        body += data + b'\0' * (-len(data) % 4)
    d = (b'PWAD' + __import__('struct').pack('<II', len(items), 12) + directory).ljust(chip.DATA_START, b'\0') + body
    return chip.with_crc(d.ljust(chip.SIZE - 4, tail))
