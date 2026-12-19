"""Synthetic regression test for defects.py (no DNG / camera needed)."""
import os
import sys
import unittest
import unittest.mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from m9mender.core import detect as defects  # noqa: E402


class _Img:
    pass


class T(unittest.TestCase):
    def test_dark_frame(self):
        rng = np.random.default_rng(1)
        h, w = 600, 800
        a = rng.normal(200, 4, (h, w)).astype(np.float32)
        hot = [(100, 50), (333, 421), (799, 599)]
        for x, y in hot:
            a[y, x] += 300
        a[100:400, 250] += 60       # partial bright column
        a[:, 500] += 40             # full bright column
        a[500:503, 600:603] += 400  # 3x3 cluster
        img = _Img()
        img.cfa = np.clip(a, 0, 65535).astype(np.uint16)
        img.black, img.height, img.width = 200.0, h, w
        m = defects.detect_pixels(img, 'dark')
        cols = defects.detect_columns(img, 'dark')
        for x, y0, y1 in cols:
            m[y0:y1 + 1, x] = False
        singles, clusters = defects.clusters_from_mask(m)
        self.assertEqual(sorted(singles), sorted(hot))
        self.assertEqual(cols, [(250, 100, 399), (500, 0, 599)])
        self.assertEqual([(c['x'], c['y'], c['w'], c['h']) for c in clusters], [(600, 500, 3, 3)])

    @staticmethod
    def frame(a, black=200.0):
        img = _Img()
        img.cfa, img.black = np.clip(np.rint(a), 0, 65535).astype(np.uint16), black
        img.height, img.width = a.shape
        img.make = img.model = img.serial = img.active_area = img.crop_origin = img.crop_size = None
        return img

    def flat(self, rng, h=640, w=800):
        """Colour mosaic, dark corners, noise that depends on the light."""
        y, x = np.mgrid[:h, :w]
        light = 6000 * (1 - .6 * ((x - w / 2) ** 2 + (y - h / 2) ** 2) / ((w ** 2 + h ** 2) / 4))
        light = light * np.where(x % 2 == y % 2, np.where(x % 2, .6, .45), 1)
        return light, 200 + light + rng.normal(0, 1, (h, w)) * np.sqrt(light * .27 + 36)

    def test_single_pixels_are_not_columns(self):
        """In a colour mosaic, one dead pixel used to shift the median of a whole block."""
        light, a = self.flat(np.random.default_rng(2))
        a[300, 400] -= .9 * light[300, 400]
        a[200:205, 100:105] -= .8 * light[200:205, 100:105]     # its middle has no healthy neighbours at distance 2
        a[:, 600] -= .1 * light[:, 600]
        img = self.frame(a)
        self.assertEqual(defects.detect_columns(img, 'flat'), [(600, 0, 639)])
        m = defects.detect_pixels(img, 'flat')
        self.assertTrue(m[300, 400] and m[200:205, 100:105].all())
        self.assertEqual(m.sum(), 26)

    def test_dark_and_flat_are_judged_separately(self):
        """A hot pixel shows only in the long dark frames, a dead one only in the flat frames."""
        rng, files = np.random.default_rng(3), {}
        for i in range(6):
            a = rng.normal(200, 4, (640, 800)) if i < 4 else self.flat(rng)[1]
            if i in (2, 3):
                a[100, 50] += 300
            if i >= 4:
                a[500, 700] = 300
            a[30 + 50 * i, 333] += 5000             # once only, such as a cosmic ray
            files[f'{i}.dng'] = self.frame(a)
        with unittest.mock.patch.object(defects, 'RawImage', files.get):
            d = defects.analyze(list(files)[:4], list(files)[4:])
        self.assertEqual(d['pixels'], [[50, 100], [700, 500]])
        self.assertEqual((d['columns'], d['column_segments'], d['clusters']), ([], [], []))

    def test_few_distinct_values(self):
        """Compressed DNGs: noise of about one step must not look like columns."""
        for seed in range(3):
            a = 200 + 8 * np.rint(np.random.default_rng(seed).normal(0, .8, (1600, 1600)))
            self.assertEqual(defects.detect_columns(self.frame(a), 'dark'), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
