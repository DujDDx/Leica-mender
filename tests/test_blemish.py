"""Tests for blemish.py (synthetic, no firmware needed)."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from m9mender.core import blemish  # noqa: E402

FULL = {'pixels': [{'x': 10, 'y': 20}],
        'columns': [{'x': 1234, 'y0': 0, 'y1': 3515}],
        'double_columns': [{'x': 2000, 'y0': 100, 'y1': 200}],
        'rows': [{'y': 50, 'x0': 60, 'x1': 70}],
        'clusters': [blemish.cluster([(100, 200), (106, 203)]), blemish.cluster([(300, 300), (301, 301)])]}


def defects(**k):
    return {'camera': {'width': 5216, 'height': 3472}, 'pixels': [], 'columns': [], 'column_segments': [],
            'clusters': [], **k}


class T(unittest.TestCase):
    def test_roundtrip(self):
        b = blemish.build(FULL, created=1)
        t = blemish.parse(b)
        self.assertEqual({n: t[n] for n, _ in blemish.REC}, FULL)
        self.assertEqual(blemish.build(t), b)
        self.assertEqual(len(t['clusters'][0]['mask']), 2)      # 7 x 4 pixels
        self.assertEqual(blemish.cluster_points(t['clusters'][0]), [(100, 200), (106, 203)])

    def test_damaged(self):
        b = blemish.build(FULL)
        for bad in (b[:20], b[:-2], b + b'\0\0', b[:0x18] + struct.pack('<H', 9) + b[0x1a:]):
            with self.assertRaises(ValueError):
                blemish.parse(bad)

    def test_limits(self):
        def bad(**k):
            self.assertTrue(blemish.validate(k), k)
            with self.assertRaises(ValueError):
                blemish.build(k)
        bad(col_segments=[])                                        # names used before the format was known
        bad(columns=[{'x': 100, 'y0': 0, 'len': 10}])
        bad(columns=[{'x': 100, 'y0': 0, 'y1': 3516}])
        bad(columns=[{'x': 100, 'y0': 10, 'y1': 9}])
        bad(pixels=[{'x': 3, 'y': 100}])
        bad(pixels=[{'x': 100, 'y': 3512}])
        bad(version=2)
        bad(clusters=[blemish.cluster([(100 + i % 7, 100 + i // 7) for i in range(43)])])
        bad(clusters=[blemish.cluster([(100, 100), (150, 150)])])
        c = [blemish.cluster([(100, 100)])]
        col = [{'x': 100, 'y0': 0, 'y1': 9}]
        self.assertEqual(blemish.validate({'columns': col * 331, 'clusters': c}), [])       # 1996 bytes
        bad(columns=col * 332, clusters=c)
        self.assertEqual(blemish.validate({'columns': col * 332}), [])

    def test_convert(self):
        t = blemish.from_defects(defects(
            pixels=[[0, 0], [5215, 3471]], columns=[100, 200, 201], column_segments=[[300, 0, 50], [400, 10, 3471]],
            clusters=[{'x': 10, 'y': 10, 'w': 2, 'h': 2, 'pixels': [[10, 10], [11, 11]]}]), FULL)
        self.assertEqual(t['pixels'], FULL['pixels'] + [{'x': 26, 'y': 22}, {'x': 5241, 'y': 3493}])
        self.assertEqual(t['columns'], FULL['columns'] + [{'x': 126, 'y0': 0, 'y1': 3515}, {'x': 326, 'y0': 0, 'y1': 72},
                                                          {'x': 426, 'y0': 32, 'y1': 3515}])
        self.assertEqual(t['double_columns'], FULL['double_columns'] + [{'x': 226, 'y0': 0, 'y1': 3515}])
        self.assertEqual(blemish.cluster_points(t['clusters'][-1]), [(36, 32), (37, 33)])
        self.assertEqual(len(FULL['pixels']), 1)                    # base is not modified
        with self.assertRaisesRegex(ValueError, 'Three or more'):
            blemish.from_defects(defects(columns=[1, 2, 3]))
        with self.assertRaisesRegex(ValueError, 'coordinates are unknown'):
            blemish.from_defects({**defects(), 'camera': {'width': 5212, 'height': 3468}})

    def test_neighbours_are_joined(self):
        """The firmware would use one to correct the other, see test_endtoend.py."""
        base = {'pixels': [{'x': 1000, 'y': 1000}, {'x': 2000, 'y': 2000}], 'columns': [{'x': 3000, 'y0': 0, 'y1': 3515}],
                'clusters': [blemish.cluster([(1500, 1500), (1501, 1501)])]}
        dng = lambda *p: [[x - blemish.DNG_X, y - blemish.DNG_Y] for x, y in p]
        t = blemish.from_defects(defects(pixels=dng((1001, 1000), (1502, 1500), (3002, 500), (4000, 100))), base)
        self.assertEqual(t['pixels'], [{'x': 2000, 'y': 2000}, {'x': 4000, 'y': 100}])
        self.assertEqual(t['columns'], base['columns'])
        self.assertEqual([set(blemish.cluster_points(c)) for c in t['clusters']],
                         [{(1000, 1000), (1001, 1000)}, {(1500, 1500), (1501, 1501), (1502, 1500)},
                          {(3002, 500)} | {(3000, y) for y in range(496, 505)}])
        # old pixel beside a new column
        t = blemish.from_defects(defects(columns=[2001 - blemish.DNG_X]), base)
        self.assertEqual(sorted(c['x'] for c in t['clusters']), [1500, 2000])
        self.assertEqual(t['pixels'], [{'x': 1000, 'y': 1000}])
        # too many for the space that clusters have: stored one by one
        many = dng(*[(100 + 20 * (i % 200) + j, 100 + 20 * (i // 200)) for i in range(400) for j in (0, 3)])
        t = blemish.from_defects(defects(pixels=many))
        self.assertEqual((len(t['pixels']), t['clusters']), (800, []))


if __name__ == '__main__':
    unittest.main()
