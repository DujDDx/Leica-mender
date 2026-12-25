"""The strict SD-card procedure on a folder that stands in for the card, with failures at every step."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixtures import chip_image  # noqa: E402
from m9mender.errors import MenderError  # noqa: E402
from m9mender.write import sdcard  # noqa: E402
from m9mender.write.volumes import FolderBackend  # noqa: E402

KEY = 'SIM0012345'


class Card(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.card = self.tmp.name
        os.makedirs(os.path.join(self.card, 'DCIM'))
        self.image = chip_image()

    def tearDown(self):
        self.tmp.cleanup()

    def files(self):
        return sorted(n for n in os.listdir(self.card))

    def read(self, name):
        with open(os.path.join(self.card, name), 'rb') as f:
            return f.read()

    def vol(self, backend):
        return backend.volumes()[0]

    def test_backup_card(self):
        with open(os.path.join(self.card, 'm9dbgcmd.ini'), 'wb') as f:
            f.write(b'ep e 0 0\r\nep l 0 0\r\n')         # left from an earlier repair: must not stay
        with open(os.path.join(self.card, 'EEPROM.BIN'), 'wb') as f:
            f.write(b'old')
        b = FolderBackend(self.card)
        r = sdcard.prepare(b, self.vol(b), 'backup')
        self.assertEqual(self.read('M9DBGCMD.INI'), b'ep s 0 0\r\nsong\r\n')
        self.assertNotIn('EEPROM.BIN', self.files())
        self.assertIn('M9M_OLD', self.files())
        self.assertTrue(r['ejected'])
        self.assertEqual(b.calls.index('remount') > b.calls.index('sync_file'), True)

    def test_write_card(self):
        b = FolderBackend(self.card)
        r = sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, confirm='2345')
        self.assertEqual(self.read('EEPROM.BIN'), self.image)
        self.assertEqual(self.read('M9DBGCMD.INI'), b'ep e 0 0\r\nep l 0 0\r\nsong\r\n')
        self.assertEqual([s['step'] for s in r['steps']][:3], ['clear', 'write', 'write'])
        self.assertEqual([s.get('file') for s in r['steps'] if s['step'] == 'write'], ['EEPROM.BIN', 'M9DBGCMD.INI'])

    def test_confirmation_and_damaged_image(self):
        b = FolderBackend(self.card)
        for kwargs in ({'confirm': '9999'}, {'confirm': None}):
            with self.assertRaises(MenderError):
                sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, **kwargs)
        with self.assertRaises(MenderError):
            sdcard.prepare(b, self.vol(b), 'write', self.image[:-1] + b'x', KEY, confirm='2345')
        self.assertEqual(self.files(), ['DCIM'])

    def test_unsuitable_cards(self):
        for props, code in (({'filesystem': 'exFAT'}, 'sd.filesystem'), ({'partitions': 2}, 'sd.partitions'),
                            ({'size': 64 << 30}, 'sd.capacity'), ({'removable': False}, 'sd.not_removable')):
            b = FolderBackend(self.card, **props)
            with self.subTest(code), self.assertRaises(MenderError) as e:
                sdcard.prepare(b, self.vol(b), 'backup')
            self.assertEqual(e.exception.code, code)
        self.assertEqual(self.files(), ['DCIM'])

    def test_failure_at_every_step_never_leaves_a_bad_command_file(self):
        b = FolderBackend(self.card)
        sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, confirm='2345')
        steps = len(b.calls)
        self.assertGreater(steps, 4)
        for fail_at in range(1, steps + 1):
            with self.subTest(fail_at=fail_at):
                for name in os.listdir(self.card):
                    if name != 'DCIM':
                        p = os.path.join(self.card, name)
                        __import__('shutil').rmtree(p) if os.path.isdir(p) else os.remove(p)
                with open(os.path.join(self.card, 'EEPROM.BIN'), 'wb') as f:
                    f.write(self.image[:1000])                     # an incomplete file from before
                b = FolderBackend(self.card, fail_at=fail_at)
                try:
                    sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, confirm='2345')
                    self.assertEqual(b.calls[-1], 'eject')          # only this failure is no error: the card is good
                    self.assertEqual(self.read('EEPROM.BIN'), self.image)
                except OSError:
                    self.assertNotIn('M9DBGCMD.INI', self.files())

    def test_card_gone_before_it_was_checked(self):
        # unmounted and not mounted again: the command file cannot be removed, so the user must be told
        class Gone(FolderBackend):
            def remount(self, vol):
                os.rename(vol.path, vol.path + '.away')
                raise MenderError('sd.remount', detail='test')
        b = Gone(self.card)
        try:
            with self.assertRaises(MenderError) as e:
                sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, confirm='2345')
        finally:
            os.rename(self.card + '.away', self.card)
        self.assertEqual(e.exception.code, 'sd.undo')

    def test_readback_difference_removes_command_file(self):
        class Bad(FolderBackend):
            def read_uncached(self, path):
                data = super().read_uncached(path)
                return data[:-1] + b'?' if path.endswith('EEPROM.BIN') else data
        b = Bad(self.card)
        with self.assertRaises(MenderError) as e:
            sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, confirm='2345')
        self.assertEqual(e.exception.code, 'sd.readback')
        self.assertNotIn('M9DBGCMD.INI', self.files())

    def test_system_files_are_removed(self):
        class Mac(FolderBackend):
            def sync_file(self, f):
                super().sync_file(f)
                with open(os.path.join(os.path.dirname(f.name), '._' + os.path.basename(f.name)), 'wb') as g:
                    g.write(b'\0\5\26\7')           # AppleDouble file made by the system
        b = Mac(self.card)
        sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, confirm='2345')
        self.assertFalse([n for n in self.files() if n.startswith('._')])

    def test_collect_backup(self):
        b = FolderBackend(self.card)
        sdcard.prepare(b, self.vol(b), 'backup')
        with open(os.path.join(self.card, 'EEPROM.BIN'), 'wb') as f:        # what the camera does
            f.write(self.image)
        r = sdcard.collect(b, self.vol(b))
        self.assertTrue(r['ok'])
        self.assertEqual(r['data'], self.image)
        self.assertEqual(r['identity']['ccd'], KEY)
        self.assertNotIn('M9DBGCMD.INI', self.files())
        self.assertNotIn('EEPROM.BIN', self.files())

    def test_collect_write_card(self):
        b = FolderBackend(self.card)
        sdcard.prepare(b, self.vol(b), 'write', self.image, KEY, confirm='2345')
        self.assertEqual(sdcard.inspect(self.vol(b)), {'ini': 'write', 'data': len(self.image)})
        r = sdcard.collect(b, self.vol(b), expected=self.image)
        self.assertTrue(r['ok'])
        self.assertNotIn('M9DBGCMD.INI', self.files())


if __name__ == '__main__':
    unittest.main()
