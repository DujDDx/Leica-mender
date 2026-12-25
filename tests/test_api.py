"""The whole guided flow through the API the interface uses: folder cards, a fake PTP camera, no real DNG decoding."""
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixtures import chip_image  # noqa: E402
from m9mender import api as api_mod  # noqa: E402
from m9mender.core import chip, pwad  # noqa: E402
from m9mender.write import ptp  # noqa: E402
from m9mender.write.volumes import FolderBackend  # noqa: E402

DETECTED = {'camera': {'make': 'Leica', 'model': 'M9 Digital Camera', 'serial': '1234567', 'width': 5216, 'height': 3472,
                       'active_area': None, 'crop_origin': None, 'crop_size': None},
            'frames': [], 'settings': {}, 'pixels': [[2974, 978], [4074, 578]], 'columns': [], 'column_segments': [[2574, 778, 1877]],
            'rows': [], 'row_segments': [], 'clusters': [{'x': 1174, 'y': 2478, 'w': 2, 'h': 2, 'pixels': [[1174, 2478], [1175, 2479]]}]}


def open_read(path):
    with open(path, 'rb') as f:
        return f.read()


class FakeImage:
    def __init__(self, path):
        self.model, self.serial, self.width, self.height = 'M9 Digital Camera', '1234567', 5216, 3472
        self.is_mono, self.iso, self.exposure, self.stored_bits, self.black = False, 160, 2.0, 16, 0.0
        self.cfa = np.full((3472, 5216), 50, np.uint16)
        self.cfa[978, 2974] = 900


class FakeCamera:
    """Answers PTP like the M9 for the operations the program uses; keeps CCDDATA like the firmware does."""

    def __init__(self, image, model='M9 Digital Camera', version='1.216'):
        self.chip, self.model, self.version, self.out, self.pending = bytearray(image), model, version, [], None
        self.writes = []

    def transport(self):
        return self

    def _ccd(self):
        return chip.Chip(bytes(self.chip)).ccddata

    def write(self, data):
        length, kind, code, tid = struct.unpack_from('<IHHI', data)
        params = struct.unpack_from(f'<{(length - 12) // 4}I', data, 12)
        if code == 0x9109:
            self.pending = (tid, params)
            return
        self.reply(code, tid, params)

    def write_data(self, data):
        tid, params = self.pending
        payload = data[12:]
        self.writes.append((params, payload))
        body = pwad.replace(bytes(self.chip[:-4]), 'CCDDATA', payload, fixed_size=chip.SIZE - 4)
        self.chip = bytearray(chip.with_crc(body))
        self.out.append(struct.pack('<IHHI', 12, 3, 0x2001, tid))

    def reply(self, code, tid, params):
        def data(d):
            self.out.append(struct.pack('<IHHI', 12 + len(d), 2, code, tid) + d)
        s = lambda text: bytes([len(text) + 1]) + (text + '\0').encode('utf-16-le')
        if code == 0x1001:
            ops = [0x1001, 0x1002, 0x1003, 0x9109, 0x910A]
            arr = lambda a: struct.pack('<I', len(a)) + struct.pack(f'<{len(a)}H', *a)
            data(struct.pack('<HIH', 100, 6, 100) + s('') + struct.pack('<H', 0) + arr(ops) + arr([]) * 4
                 + s('Leica Camera AG') + s(self.model) + s(self.version) + s('1234567'))
        elif code == 0x910A:
            size, typ, sub = params
            blob = self._ccd() if (typ, sub) == (5, 7) else dict(pwad.members(self._ccd()))['BLEMISH']
            data(blob.ljust(size, b'\xee'))
        self.out.append(struct.pack('<IHHI', 12, 3, 0x2001, tid))

    def read_container(self, slow=False):
        return self.out.pop(0)

    def close(self):
        pass


@mock.patch.object(api_mod, 'RawImage', FakeImage)
@mock.patch.object(api_mod.detect, 'analyze', lambda *a, **k: DETECTED)
class GuidedFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.card = os.path.join(self.tmp.name, 'card')
        os.makedirs(self.card)
        self.frames = []
        for i in range(2):
            p = os.path.join(self.tmp.name, f'L{i}.DNG')
            with open(p, 'wb') as f:
                f.write(b'fake dng %d' % i)
            self.frames.append(p)
        self.image = chip_image()
        self.camera = FakeCamera(self.image)
        self.api = api_mod.Api(home=os.path.join(self.tmp.name, 'home'), backend=FolderBackend(self.card), transport=self.camera.transport)

    def tearDown(self):
        self.tmp.cleanup()

    def ok(self, name, *args):
        r = getattr(self.api, name)(*args)
        self.assertTrue(r['ok'], (name, r.get('error')))
        return r

    def fail(self, name, *args):
        r = getattr(self.api, name)(*args)
        self.assertFalse(r['ok'], name)
        return r['error']['code']

    def camera_runs_card(self, chip_now):
        """What the camera does with our cards: `ep s` writes the chip to the card; `ep e` + `ep l` take EEPROM.BIN."""
        with open(os.path.join(self.card, 'M9DBGCMD.INI'), 'rb') as f:
            ini = f.read()
        if b'ep s' in ini:
            with open(os.path.join(self.card, 'EEPROM.BIN'), 'wb') as f:
                f.write(chip_now)
            return chip_now
        with open(os.path.join(self.card, 'EEPROM.BIN'), 'rb') as f:
            return f.read()

    def backup(self):
        self.ok('set_method', self.method)
        vid = self.ok('volumes')['volumes'][0]['id']
        self.ok('sd_prepare_backup', vid)
        self.camera_runs_card(self.image)
        r = self.ok('sd_collect_backup', vid)
        self.assertEqual(r['identity']['key'], 'SIM0012345')
        self.assertEqual(r['method'], self.method)
        return vid

    def through_package(self):
        vid = self.backup()
        self.assertEqual(self.fail('import_frames', self.frames[:1]), 'ws.frames')
        self.ok('import_frames', self.frames)
        self.assertEqual(self.fail('build_package'), 'ws.step_locked')
        r = self.ok('run_detection')
        self.assertEqual(r['draft']['problems'], [])
        r = self.ok('build_package')
        self.assertEqual(r['package']['method'], self.method)
        return vid

    def test_sd(self):
        self.method = 'sd'
        vid = self.through_package()
        self.assertEqual(self.fail('sd_prepare_write', vid, '0000'), 'sd.confirm')
        self.ok('sd_prepare_write', vid, '4567')
        written = self.camera_runs_card(None)
        r = self.ok('sd_collect_write', vid, True)
        self.assertTrue(r['write'])
        self.assertFalse(os.path.exists(os.path.join(self.card, 'M9DBGCMD.INI')))
        self.ok('sd_prepare_backup', vid)
        self.camera_runs_card(written)
        r = self.ok('sd_collect_backup', vid, 'verify')
        self.assertTrue(r['verify_ok'])
        self.assertTrue(r['verified']['ok'])
        self.assertTrue(all(s['done'] for s in r['steps']))
        # expert views
        self.assertEqual(self.ok('chip_info')['identity']['ccd'], 'SIM0012345')
        diff = self.ok('compare', 'baseline', 'draft')['diff']
        self.assertEqual(len(diff['pixels']['only_b']), 2)
        self.assertIn('write', [e['action'] for e in self.ok('audit')['entries']])
        p = self.ok('preview', 3000, 1000, 16)
        self.assertTrue(p['available'] and p['estimate'])

    def write_by_card(self):
        self.method = 'sd'
        vid = self.through_package()
        self.ok('sd_prepare_write', vid, '4567')
        written = self.camera_runs_card(None)
        self.ok('sd_collect_write', vid, True)
        return vid, written

    def test_verify_after_rollback(self):
        vid, _ = self.write_by_card()
        self.ok('sd_prepare_write', vid, '4567', True, True)
        now = self.camera_runs_card(None)
        self.assertEqual(now, self.image)
        self.assertEqual(self.ok('sd_collect_write', vid, True)['recorded'], 'rollback')
        self.ok('sd_prepare_backup', vid)
        self.camera_runs_card(now)
        self.assertTrue(self.ok('sd_collect_backup', vid, 'verify')['verify_ok'])
        self.assertFalse(self.ok('summary')['steps'][-1]['done'])       # nothing of the draft is in the camera

    def test_verify_does_not_take_the_write_card(self):
        # the write card holds the expected data itself: reading it says nothing about the camera
        vid, _ = self.write_by_card()
        self.ok('sd_prepare_write', vid, '4567')
        self.assertEqual(self.fail('sd_collect_backup', vid, 'verify'), 'sd.not_backup_card')
        self.assertIsNone(self.ok('summary')['verified'])
        self.assertIn('M9DBGCMD.INI', os.listdir(self.card))            # untouched
        self.ok('sd_collect_write', vid, True)

    def test_wrong_card_does_not_end_a_pending_write(self):
        self.method = 'sd'
        vid = self.through_package()
        self.ok('sd_prepare_write', vid, '4567')
        ours = {n: open_read(os.path.join(self.card, n)) for n in ('M9DBGCMD.INI', 'EEPROM.BIN')}
        self.ok('sd_prepare_backup', vid)                               # another card in the same reader
        self.assertEqual(self.fail('sd_collect_write', vid, True), 'sd.not_write_card')
        for n, d in ours.items():
            with open(os.path.join(self.card, n), 'wb') as f:
                f.write(d)
        self.assertTrue(self.ok('sd_collect_write', vid, True)['write'])
        self.assertNotIn('M9DBGCMD.INI', os.listdir(self.card))

    def test_verify_with_another_camera(self):
        vid, _ = self.write_by_card()
        home = self.ok('summary')['workspace']
        self.ok('sd_prepare_backup', vid)
        self.camera_runs_card(chip_image(ccd='SIM0099999'))
        self.assertEqual(self.fail('sd_collect_backup', vid, 'verify'), 'camera.wrong')
        s = self.ok('summary')
        self.assertEqual((s['workspace'], s['verified']), (home, None))

    def test_usb_no_answer_after_the_data_were_sent(self):
        # the camera may be erasing the chip right now: say so, never send again, let the user verify after a restart
        self.method = 'usb'
        self.through_package()
        real, asked = self.camera.read_container, []

        def silent(slow=False):
            asked.append(slow)
            if slow:
                self.camera.out.clear()
                raise OSError('timed out')
            return real()
        self.camera.read_container = silent
        self.assertEqual(self.fail('usb_write', '4567'), 'usb.uncertain')
        self.assertEqual(len(self.camera.writes), 1)
        self.assertTrue(asked[-1])                                      # not even CloseSession afterwards
        self.assertFalse(self.ok('summary')['written'][-1]['confirmed'])
        self.assertIn('write', [e['action'] for e in self.ok('audit')['entries']])
        self.camera.read_container = real
        self.assertTrue(self.ok('usb_verify')['result']['ok'])

    def test_usb(self):
        self.method = 'usb'
        self.through_package()
        self.assertEqual(self.fail('usb_write', '0000'), 'sd.confirm')
        self.assertEqual(self.ok('usb_status')['camera']['can_write'], True)
        r = self.ok('usb_write', '4567')
        self.assertEqual([w[0] for w in self.camera.writes], [(len(self.camera.writes[0][1]), 5, 7)])
        self.assertEqual(r['written'][-1]['method'], 'usb')
        r = self.ok('usb_verify')
        self.assertTrue(r['result']['ok'])

    def test_usb_refuses_a_camera_that_changed(self):
        self.method = 'usb'
        self.through_package()
        other = chip_image(tab={'pixels': [{'x': 100, 'y': 100}], 'columns': [], 'double_columns': [], 'rows': [], 'clusters': []})
        self.camera.chip = bytearray(other)
        self.assertEqual(self.fail('usb_write', '4567'), 'usb.baseline')
        self.assertEqual(self.camera.writes, [])

    def test_unsupported_firmware(self):
        self.method = 'usb'
        self.through_package()
        self.camera.version = '2.0'
        self.assertEqual(self.fail('usb_write', '4567'), 'camera.unsupported')

    def test_factory_records_are_locked(self):
        self.method = 'sd'
        self.backup()
        d = self.ok('draft')
        factory = d['records']['columns'][0]['record']
        self.assertEqual(self.fail('draft_edit', 'remove', 'columns', factory), 'app.factory_locked')
        self.ok('set_settings', {'factory_unlocked': True})
        d = self.ok('draft_edit', 'remove', 'columns', factory)
        self.assertEqual(d['problems'], [])
        self.assertEqual(d['removed_factory'], [{'kind': 'columns', 'record': factory}])
        d = self.ok('draft_edit', 'add', 'pixels', None, {'x': 2, 'y': 5})
        self.assertEqual(d['problems'][0]['code'], 'table.pixel_edge')
        self.assertEqual(self.fail('build_package', True), 'table.cannot_store')

    def test_whitelist_in_session(self):
        s = ptp.Session(self.camera)
        for code, params in ((0x9109, [10, 5, 7]), (0x9109, [10, 5, 1]), (0x100B, [1]), (0x910A, [10, 0x13, 0])):
            with self.assertRaises(api_mod.MenderError):
                s.transaction(code, params)
        self.assertEqual(self.camera.writes, [])

    def test_only_endpoints_are_public(self):
        # pywebview hands every public attribute (nested objects too) to the page: only the checked endpoints may be there
        self.ok('summary')
        public = [n for n in dir(self.api) if not n.startswith('_')]
        self.assertTrue(public)
        for n in public:
            self.assertTrue(getattr(getattr(self.api, n), 'endpoint', False), n)


if __name__ == '__main__':
    unittest.main()
