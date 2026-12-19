"""Minimal, dependency-free (numpy only) DNG raw-CFA reader for Leica M9 / M-E / M9-P / Monochrom DNGs.

Supports the two formats the M9 writes:
  * uncompressed 16-bit CFA (BitsPerSample 16, Compression 1)
  * "compressed" 8-bit CFA with a LinearizationTable (BitsPerSample 8, Compression 1)

Returns the *raw* CFA array exactly as stored (no cropping), plus useful tags
(DefaultCropOrigin/Size, ActiveArea, BlackLevel, WhiteLevel, Make/Model/Serial).
"""
import struct

import numpy as np

TYPES = {1: ('B', 1), 2: ('s', 1), 3: ('H', 2), 4: ('I', 4), 5: ('II', 8), 6: ('b', 1),
         7: ('B', 1), 8: ('h', 2), 9: ('i', 4), 10: ('ii', 8), 11: ('f', 4), 12: ('d', 8), 13: ('I', 4)}

T_SUBIFDS = 330
T_NEWSUBFILE = 254


class Tiff:
    def __init__(self, data: bytes):
        self.d = data
        bo = data[:2]
        if bo == b'II':
            self.e = '<'
        elif bo == b'MM':
            self.e = '>'
        else:
            raise ValueError('not a TIFF/DNG file')
        if struct.unpack(self.e + 'H', data[2:4])[0] != 42:
            raise ValueError('bad TIFF magic')
        self.first = struct.unpack(self.e + 'I', data[4:8])[0]

    def ifd(self, off):
        e, d = self.e, self.d
        n = struct.unpack_from(e + 'H', d, off)[0]
        tags = {}
        for i in range(n):
            tag, typ, cnt, val = struct.unpack_from(e + 'HHI4s', d, off + 2 + 12 * i)
            fmt, sz = TYPES.get(typ, ('B', 1))
            total = sz * cnt
            raw = val if total <= 4 else d[struct.unpack(e + 'I', val)[0]:][:total]
            if typ == 2:
                v = raw[:cnt].split(b'\0', 1)[0].decode('latin1', 'replace')
            elif typ in (5, 10):
                nums = struct.unpack(e + fmt[0] * (2 * cnt), raw[:total])
                v = [nums[2 * k] / nums[2 * k + 1] if nums[2 * k + 1] else 0 for k in range(cnt)]
            elif typ in (1, 7, 6) and cnt > 4:
                v = raw[:cnt]
            else:
                v = list(struct.unpack(e + fmt * cnt, raw[:total]))
            tags[tag] = v
        nxt = struct.unpack_from(e + 'I', d, off + 2 + 12 * n)[0]
        return tags, nxt

    def all_ifds(self):
        out = []
        todo = [self.first]
        seen = set()
        while todo:
            off = todo.pop(0)
            if not off or off in seen or off >= len(self.d):
                continue
            seen.add(off)
            tags, nxt = self.ifd(off)
            out.append(tags)
            if T_SUBIFDS in tags:
                todo.extend(tags[T_SUBIFDS])
            if 34665 in tags:  # Exif IFD (exposure time / ISO live here)
                todo.extend(tags[34665])
            todo.append(nxt)
        return out


def first(v, default=None):
    if v is None:
        return default
    if isinstance(v, (list, tuple)):
        return v[0] if v else default
    return v


class RawImage:
    def __init__(self, path):
        data = open(path, 'rb').read()
        t = Tiff(data)
        ifds = t.all_ifds()
        main = ifds[0]
        raw = None
        for tags in ifds:
            # NewSubFileType 0 = full-resolution main image; PhotometricInterpretation 32803 = CFA, 34892 = LinearRaw
            if first(tags.get(T_NEWSUBFILE), 0) == 0 and first(tags.get(262)) in (32803, 34892):
                raw = tags
                break
        if raw is None:
            raise ValueError('no raw CFA IFD found')
        self.make = first(main.get(271), '')
        self.model = first(main.get(272), '')
        self.serial = first(main.get(50735), '') or first(main.get(42033), '')
        self.unique_model = first(main.get(50708), '')
        w, h = first(raw[256]), first(raw[257])
        bps = first(raw[258])
        comp = first(raw.get(259), 1)
        if comp != 1:
            raise ValueError(f'unsupported DNG compression {comp} (M9 writes uncompressed)')
        offs = raw.get(273) or raw.get(324)
        cnts = raw.get(279) or raw.get(325)
        if 324 in raw:
            raise ValueError('tiled DNG not supported')
        buf = b''.join(data[o:o + c] for o, c in zip(offs, cnts))
        if bps == 16:
            dt = np.dtype(t.e + 'u2')
            a = np.frombuffer(buf, dtype=dt, count=w * h).reshape(h, w)
        elif bps == 8:
            a = np.frombuffer(buf, dtype=np.uint8, count=w * h).reshape(h, w)
        elif bps == 12:  # packed big-endian 12-bit (not used by M9, kept for safety)
            b = np.frombuffer(buf, dtype=np.uint8, count=w * h * 3 // 2).astype(np.uint16)
            b = b.reshape(-1, 3)
            p0 = (b[:, 0] << 4) | (b[:, 1] >> 4)
            p1 = ((b[:, 1] & 0xf) << 8) | b[:, 2]
            a = np.stack([p0, p1], 1).reshape(h, w)
        else:
            raise ValueError(f'unsupported BitsPerSample {bps}')
        lin = raw.get(50712)
        self.stored_bits = bps
        if lin is not None:
            lut = np.asarray(lin, dtype=np.uint16)
            a = lut[np.minimum(a, len(lut) - 1)]
        self.cfa = np.ascontiguousarray(a).astype(np.uint16)
        self.width, self.height = w, h
        self.black = float(np.mean(raw.get(50714, [0])))
        self.white = float(first(raw.get(50717), 65535 if bps == 16 else 16383))
        self.active_area = raw.get(50829)  # top, left, bottom, right
        self.crop_origin = raw.get(50719)
        self.crop_size = raw.get(50720)
        self.cfa_pattern = raw.get(33422)
        self.is_mono = first(raw.get(262)) == 34892
        exif = {}
        for tags in ifds:
            exif.update({k: v for k, v in tags.items() if k in (33434, 34855, 37386)})
        self.exposure = first(main.get(33434) or exif.get(33434))
        self.iso = first(main.get(34855) or exif.get(34855))

    def __repr__(self):
        return (f'<RawImage {self.make} {self.model} sn={self.serial} {self.width}x{self.height} '
                f'{self.stored_bits}bit black={self.black} white={self.white} iso={self.iso} t={self.exposure}>')

