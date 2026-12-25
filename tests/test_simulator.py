"""End to end in the simulated camera of Leica-bedrock: the original firmware 1.216 runs the cards this program makes and
answers its USB commands.  Skipped when Leica-bedrock, its simulator or the firmware are missing.

    LEICA_BEDROCK = folder of the Leica-bedrock repository (default: next to this one)

A simulation is not a camera: the flash chips are stand-ins.  See docs/technical.md.
"""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from m9mender.core import blemish, chip, package  # noqa: E402
from m9mender.errors import MenderError  # noqa: E402
from m9mender.write import ptp, sdcard, usb  # noqa: E402
from m9mender.write.volumes import FolderBackend  # noqa: E402

BEDROCK = os.environ.get('LEICA_BEDROCK', os.path.join(os.path.dirname(ROOT), 'Leica-bedrock'))
try:
    sys.path.append(BEDROCK)
    import bedrock
    from bedrock import firmware, toolchain
    MISSING = toolchain.missing() or not os.path.exists(firmware.DEFAULT)
except ImportError:
    MISSING = True
TABLE_IN_RAM = 0x387CE0         # where the BF547 keeps the table in use


class Endpoint:
    wMaxPacketSize = 512

    def __init__(self, bus):
        self.bus = bus


class SimTransport:
    """The simulator's end of the USB cable, with the interface of ptp.LibusbTransport."""

    def __init__(self, cam, timeout=20):
        cam.usb.plug()
        cam.usb.control(0x80, 6, 0x100, 0, 18)
        cam.usb.control(0, 9, 1)
        self.cam, self.timeout = cam, timeout

    def write(self, data):
        self.cam.usb.write(5, data, self.timeout)

    write_data = write

    def read_container(self, slow=False):
        import struct
        buf = bytes(self.cam.usb.read(5, 512 * 64, self.timeout))
        if not buf:
            buf = bytes(self.cam.usb.read(5, 512 * 64, self.timeout))
        length = struct.unpack_from('<I', buf, 0)[0]
        while len(buf) < length:
            buf += bytes(self.cam.usb.read(5, min(length - len(buf) + 512, 1 << 20), self.timeout))
        return buf

    def close(self):
        self.cam.usb.unplug()


@unittest.skipIf(MISSING, 'Leica-bedrock, its simulator or the firmware missing')
class Simulated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = firmware.sample_chip(firmware.load())
        facts = package.check_baseline(cls.base)
        cls.draft = blemish.records(facts['table'])
        cls.draft['pixels'].append({'x': 3000, 'y': 1000})
        cls.draft['columns'].append({'x': 4001, 'y0': 280, 'y1': 1650})

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.card = self.tmp.name
        self.backend = FolderBackend(self.card)

    def tearDown(self):
        self.tmp.cleanup()

    def vol(self):
        return self.backend.volumes()[0]

    def card_files(self):
        out = {}
        for n in os.listdir(self.card):
            p = os.path.join(self.card, n)
            if os.path.isfile(p):
                with open(p, 'rb') as f:
                    out[n] = f.read()
        return out

    def put_back(self, cam):
        """The card goes back into the computer."""
        for name, data in cam.card_files().items():
            if '/' not in name.strip('/'):
                with open(os.path.join(self.card, name.strip('/')), 'wb') as f:
                    f.write(data)

    def settle(self, cam):
        cam.wait(lambda: cam.power_failed or cam.ticks >= 1100, 'start', 120)
        return cam.sensor(), cam.partitions().get('ccddata', (0, None))[1]

    def test_sd_backup_write_verify_and_rollback(self):
        key = chip.Chip(self.base).identity()['key']
        # backup card
        sdcard.prepare(self.backend, self.vol(), 'backup')
        with bedrock.Camera(self.card_files(), self.base) as cam:
            self.settle(cam)
            self.put_back(cam)
        got = sdcard.collect(self.backend, self.vol())
        self.assertTrue(got['ok'])
        self.assertTrue(got['data'] == self.base)
        self.assertNotIn('M9DBGCMD.INI', self.card_files())
        # write card
        p = package.build(got['data'], self.draft, 'sd')
        sdcard.prepare(self.backend, self.vol(), 'write', p['data'], key, confirm=sdcard.confirm_code(key))
        with bedrock.Camera(self.card_files(), self.base) as cam:
            chip_now, _ = self.settle(cam)
            self.assertTrue(chip_now == p['data'])
            self.put_back(cam)
            self.assertTrue(sdcard.collect(self.backend, self.vol(), expected=p['data'])['ok'])
            with cam.restart() as cam:              # the next start without the card
                chip_now, internal = self.settle(cam)
                self.assertTrue(chip_now == p['data'] and internal == p['data'])
                self.assertTrue(bytes(cam.ram[TABLE_IN_RAM:TABLE_IN_RAM + len(p['table'])]) == p['table'])
                sensor_after = cam.sensor()
        # verify with a second backup card
        sdcard.prepare(self.backend, self.vol(), 'backup')
        with bedrock.Camera(self.card_files(), sensor_after) as cam:
            self.settle(cam)
            self.put_back(cam)
        self.assertTrue(sdcard.collect(self.backend, self.vol())['data'] == p['data'])
        # rollback to the backup
        sdcard.prepare(self.backend, self.vol(), 'rollback', self.base, key, confirm=sdcard.confirm_code(key))
        with bedrock.Camera(self.card_files(), sensor_after) as cam:
            self.assertTrue(self.settle(cam)[0] == self.base)

    def test_usb_write(self):
        p = package.build(self.base, self.draft, 'usb')
        known = [chip.Chip(self.base).ccddata]
        with bedrock.Camera(None, self.base) as cam:
            cam.boot()
            t = SimTransport(cam)
            s = ptp.Session(t).open()
            facts = usb.write(s, p['data'], p['table'], known)
            self.assertTrue(facts['readback'] and facts['supported'])
            chip_now, internal = self.settle(cam)
            self.assertTrue(chip_now == internal)
            self.assertTrue(chip.Chip(chip_now).ccddata == p['data'])
            with cam.restart() as cam:
                cam.boot()
                s = ptp.Session(SimTransport(cam)).open()
                self.assertTrue(usb.verify_after_restart(s, p['data'], p['table'])['ok'])

    def test_usb_refuses_unknown_camera_and_other_types(self):
        p = package.build(self.base, self.draft, 'usb')
        with bedrock.Camera(None, self.base) as cam:
            cam.boot()
            s = ptp.Session(SimTransport(cam)).open()
            with self.assertRaises(MenderError) as e:
                usb.write(s, p['data'], p['table'], known_ccddata=[b'some other camera'])
            self.assertEqual(e.exception.code, 'usb.baseline')
            for code, params in ((0x9109, [100, 5, 1]), (0x9109, [100, 5, 7]), (0x1016, [1]), (0x910A, [16, 4, 0])):
                with self.assertRaises(MenderError):
                    s.transaction(code, params)
            with self.assertRaises(MenderError):
                s.write_ccddata(b'\0' * 100)
            self.assertTrue(cam.sensor() == self.base)
            self.assertFalse([ev for ev in cam.events() if ev[0] != 'sensor read'])


if __name__ == '__main__':
    unittest.main()
