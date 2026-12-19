"""Calibration chip, surgical rebuild, write packages (synthetic data, no firmware needed)."""
import os
import struct
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixtures import FACTORY, chip_image, table  # noqa: E402
from m9mender.core import blemish, chip, detect, package, pwad  # noqa: E402
from m9mender.errors import MenderError  # noqa: E402


def with_new(tab, **added):
    out = blemish.records(tab)
    for k, v in added.items():
        out[k] = out[k] + v
    return out


class Chip(unittest.TestCase):
    def test_accepts_and_identifies(self):
        c = chip.Chip(chip_image())
        self.assertEqual(c.identity()['ccd'], 'SIM0012345')
        self.assertEqual(c.identity()['key'], 'SIM0012345')
        self.assertEqual(blemish.parse(c.blemish)['pixels'], FACTORY['pixels'])

    def test_rejects(self):
        good = chip_image()
        cases = {'chip.size': good[:-1], 'chip.empty': b'\xff' * chip.SIZE, 'chip.crc': good[:100] + b'X' + good[101:],
                 'chip.not_pwad': chip.with_crc(b'XWAD' + good[4:-4])}
        for code, data in cases.items():
            with self.subTest(code), self.assertRaises(MenderError) as e:
                chip.Chip(data)
            self.assertEqual(e.exception.code, code)

    def test_ep_l_without_erase_is_detected(self):
        """The HTML tool writes with `ep l` only: flash can only clear bits, so the chip holds old AND new."""
        old = chip_image()
        new = chip.replace_blemish(chip.Chip(old), table(with_new(FACTORY, pixels=[{'x': 3000, 'y': 1000}])))
        anded = bytes(a & b for a, b in zip(old, new))
        with self.assertRaises(MenderError) as e:
            chip.Chip(anded)
        self.assertEqual(e.exception.code, 'chip.crc')


class Rebuild(unittest.TestCase):
    def check(self, tail):
        base = chip.Chip(chip_image(tail=tail))
        for extra in (1, 2, 3, 40, 401):
            with self.subTest(tail=tail, extra=extra):
                tab = with_new(FACTORY, pixels=[{'x': 100 + i, 'y': 200} for i in range(0, 2 * extra, 2)])
                new = chip.replace_blemish(base, table(tab))
                n = chip.Chip(new)
                self.assertEqual(chip.differences(base.data[:-4], new[:-4]), ['CCDDATA'])
                self.assertTrue(all(o % 4 == 0 for _, o, _ in n.entries))
                self.assertEqual(new[-5:-4], tail)
                self.assertEqual(new[:12 + 16 * 6][:28], base.data[:28])        # head and CCDDATA unchanged in front
                package.verify_sd(base, new, table(tab))

    def test_grow_and_shrink(self):
        self.check(b'\0')
        self.check(b'\xff')
        base = chip.Chip(chip_image(tab=with_new(FACTORY, pixels=[{'x': 10 + 2 * i, 'y': 300} for i in range(50)])))
        new = chip.replace_blemish(base, table())
        package.verify_sd(base, new, table())

    def test_unchanged_table_gives_same_chip(self):
        base = chip.Chip(chip_image())
        self.assertEqual(chip.replace_blemish(base, base.blemish), base.data)

    def test_nonempty_padding_is_refused(self):
        arc = bytearray(pwad.build([('A', b'abc'), ('B', b'1234')]))
        pwad.replace(bytes(arc), 'A', b'xy')
        arc[12 + 32 + 3] = 1            # the padding byte behind A
        with self.assertRaises(MenderError):
            pwad.replace(bytes(arc), 'A', b'xy')


class Package(unittest.TestCase):
    def setUp(self):
        self.base = chip_image()
        self.draft = with_new(FACTORY, pixels=[{'x': 3000, 'y': 1000}], columns=[{'x': 3266, 'y0': 280, 'y1': 1650}])

    def test_sd_and_usb(self):
        for method in ('sd', 'usb'):
            with self.subTest(method):
                p = package.build(self.base, self.draft, method, created=1)
                t = p['table']
                self.assertEqual(struct.unpack_from('<HHH', t, 0), (len(t) - 8,) * 3)
                self.assertEqual(t[0x1a:0x28], chip.Chip(self.base).blemish[0x1a:0x28])
                self.assertEqual(blemish.records(blemish.parse(t)), blemish.records(self.draft))
                if method == 'sd':
                    self.assertEqual(chip.Chip(p['data']).blemish, t)
                else:
                    self.assertEqual(dict(pwad.members(p['data']))['BLEMISH'], t)

    def test_factory_records_must_stay(self):
        draft = blemish.records(self.draft)
        draft['columns'] = draft['columns'][1:]
        with self.assertRaises(MenderError):
            package.build(self.base, draft, 'sd')
        removed = [{'kind': 'columns', 'record': FACTORY['columns'][0]}]
        package.build(self.base, draft, 'sd', allow_removed=removed)

    def test_limits_block(self):
        draft = with_new(FACTORY, pixels=[{'x': 2, 'y': 1000}])
        with self.assertRaises(MenderError):
            package.build(self.base, draft, 'sd')

    def test_html_size_field_is_refused(self):
        """The HTML tool writes total-10 into the size field at 0x04: USB reads of the table then fail."""
        t = bytearray(table())
        struct.pack_into('<I', t, 4, len(t) - 10)
        with self.assertRaises(MenderError):
            blemish.parse(bytes(t))

    def test_models(self):
        self.assertTrue(package.dng_model_supported('M9 Digital Camera'))
        self.assertTrue(package.dng_model_supported('M-E Typ 220'))
        self.assertFalse(package.dng_model_supported('M Monochrom'))
        self.assertFalse(package.dng_model_supported('M Typ 240'))


class Lines(unittest.TestCase):
    def defects(self, **k):
        return {'camera': {'width': 5216, 'height': 3472}, 'pixels': [], 'columns': [], 'column_segments': [],
                'rows': [], 'row_segments': [], 'clusters': [], **k}

    def test_vertical_lines_become_columns_not_rows(self):
        """The HTML tool stores bad columns as D records, which the firmware applies to a row."""
        t = blemish.from_defects(self.defects(column_segments=[[150, 20, 120]]), FACTORY)
        self.assertEqual(t['rows'], [])
        self.assertIn({'x': 176, 'y0': 42, 'y1': 142}, t['columns'])

    def test_rows(self):
        t = blemish.from_defects(self.defects(rows=[500], row_segments=[[900, 100, 300]]), FACTORY)
        self.assertEqual(t['rows'], [{'y': 522, 'x0': 0, 'x1': 5267}, {'y': 922, 'x0': 126, 'x1': 326}])
        self.assertEqual(blemish.validate(t), [])

    def test_known_defects_are_not_added_again(self):
        t = blemish.from_defects(self.defects(pixels=[[948 - 26, 1055 - 22]], column_segments=[[1317 - 26, 400, 900]]), FACTORY)
        self.assertEqual(blemish.records(t), blemish.records(FACTORY))

    def test_detect_rows(self):
        rng = np.random.default_rng(5)
        a = rng.normal(200, 4, (600, 800)).astype(np.float32)
        a[300, :] += 40
        a[100, 200:500] += 60

        class Img:
            pass
        img = Img()
        img.cfa, img.black = np.clip(a, 0, 65535).astype(np.uint16), 200.0
        self.assertEqual(detect.detect_rows(img, 'dark'), [(100, 200, 499), (300, 0, 799)])


if __name__ == '__main__':
    unittest.main()
