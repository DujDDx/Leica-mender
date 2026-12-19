"""Detect CCD defects (hot/dead pixels, full/partial bad columns, clusters) from Leica M9 DNG files.

Recommended captures (lens cap on / evenly lit, DNG, no long-exposure noise reduction):
  * dark frames : lens cap on, ISO 160, 1/1000s and 1s ... 4s  -> hot pixels, bright columns
  * flat frames : evenly lit white wall, out of focus, ~+1 EV  -> dead / dark pixels, dark columns

Defects are reported in *raw CFA coordinates of the DNG* (x = column, y = row, 0-based,
uncropped).  blemish.from_defects turns them into the sensor coordinates of the in-camera BLEMISH table.
"""
import numpy as np

from .dng import RawImage


def _neighbors_median(a):
    """Median of 8 neighbours of the same CFA colour for every pixel (edges reflected).
    At distance 4, not 2: most neighbours of a pixel inside a cluster of up to 7x7 are then healthy."""
    p = np.pad(a, 4, mode='reflect').astype(np.float32)
    h, w = a.shape
    nb = [p[4 + dy:4 + dy + h, 4 + dx:4 + dx + w]
          for dy in (-4, 0, 4) for dx in (-4, 0, 4) if (dy, dx) != (0, 0)]
    return np.median(np.stack(nb, 0), axis=0)


def _robust_sigma(x):
    """Noise without the defects.  The wider percentiles matter for compressed DNGs: so many equal values that the
    median deviation can be far too small, even 0."""
    lo, q1, q3, hi = np.percentile(x, (2.3, 25, 75, 97.7))
    return max((q3 - q1) / 1.349, (hi - lo) / 4) + 1e-6


def detect_pixels(img: RawImage, kind: str, k: float = 8.0, min_abs: float = None):
    """Return boolean mask of defective pixels.
    kind='dark'  -> pixels much brighter than neighbours (hot / stuck)
    kind='flat'  -> pixels much darker or brighter than neighbours (dead / weak / stuck)"""
    a = img.cfa.astype(np.float32) - img.black
    ref = _neighbors_median(a)
    diff = a - ref
    sig = _robust_sigma(diff[::7, ::7])
    if kind == 'dark':
        thr = max(k * sig, min_abs if min_abs is not None else 0.0)
        return diff > thr
    rel = diff / np.maximum(ref, 1.0)
    return (rel < -0.25) | (rel > 0.25) | (np.abs(diff) > k * 4 * sig)


def detect_columns(img, kind: str, k: float = 6.0):
    """Find whole or partial columns whose level deviates from same-colour neighbour columns.
    Returns list of (x, y0, y1) inclusive segments."""
    a = img.cfa.astype(np.float32) - img.black
    h, w = a.shape
    p = np.pad(a, ((0, 0), (4, 4)), mode='reflect')
    # reference = median of the same-colour neighbour columns x-4, x-2, x+2, x+4
    # (robust when a neighbour column is itself defective)
    ref = np.median(np.stack([p[:, 0:w], p[:, 2:w + 2], p[:, 6:w + 6], p[:, 8:w + 8]]), axis=0)
    dev = a - ref
    if kind == 'flat':
        dev /= np.sqrt(np.maximum(ref, 1))      # noise grows with the light: the same threshold for bright and dark areas
    # Medians of blocks, so that isolated pixels and small clusters do not look like short columns.  Even and odd rows
    # apart: they have different colours, and a real column defect shows in both.
    blk = 16
    nb = h // blk
    halves = [np.median(dev[:nb * blk].reshape(nb, blk, w)[:, i::2], axis=1) for i in (0, 1)]
    bad = np.ones((nb, w), bool)
    for m in halves:
        bad &= np.abs(m) > k / 2 * _robust_sigma(m)
    mean = (halves[0] + halves[1]) / 2
    bad &= (halves[0] * halves[1] > 0) & (np.abs(mean) > k * _robust_sigma(mean))
    segs = []
    for x in np.nonzero(bad.any(axis=0))[0].tolist():
        ends = np.diff(np.concatenate([[0], bad[:, x].astype(int), [0]]))
        for s, e in zip(np.nonzero(ends == 1)[0], np.nonzero(ends == -1)[0]):
            segs.append(_refine(dev[:, x], x, int(s) * blk, int(e) * blk - 1, mean[s:e, x].mean(), blk))
    return _merge_segments(segs, gap=blk)


class _Transposed:
    def __init__(self, img):
        self.cfa, self.black = img.cfa.T, img.black


def detect_rows(img, kind: str, k: float = 6.0):
    """Horizontal lines: the column search on the transposed picture.  Returns (y, x0, x1) inclusive segments."""
    return detect_columns(_Transposed(img), kind, k)


def _refine(dev, x, y0, y1, level, blk):
    """Move segment ends to the first/last row (within one block) that still deviates by > level/2."""
    h = len(dev)
    rows = np.arange(max(0, y0 - blk), min(h, y1 + blk + 1))
    # median over 5 rows to suppress noise and single pixels
    p = np.pad(dev[rows] * np.sign(level), 2, mode='edge')
    sm = np.median(np.stack([p[i:i + len(rows)] for i in range(5)]), axis=0)
    good = np.nonzero(sm > abs(level) / 2)[0]
    if len(good):
        y0, y1 = int(rows[good[0]]), int(rows[good[-1]])
    # so close to the edge, the end is only noise
    return x, 0 if y0 < blk else y0, h - 1 if y1 >= h - blk else y1


def _merge_segments(segs, gap):
    segs = sorted(segs)
    out = []
    for x, a, b in segs:
        if out and out[-1][0] == x and a <= out[-1][2] + gap + 1:
            out[-1] = (x, out[-1][1], max(out[-1][2], b))
        else:
            out.append((x, a, b))
    return out


def clusters_from_mask(mask, max_single=1):
    """Split a pixel mask into isolated pixels and clusters (8-connectivity on the same CFA colour
    plane is not required; we group any touching defect pixels)."""
    ys, xs = np.nonzero(mask)
    pts = set(zip(xs.tolist(), ys.tolist()))
    singles, clusters = [], []
    while pts:
        p = pts.pop()
        stack, grp = [p], [p]
        while stack:
            x, y = stack.pop()
            for dx in (-2, -1, 0, 1, 2):
                for dy in (-2, -1, 0, 1, 2):
                    q = (x + dx, y + dy)
                    if q in pts:
                        pts.remove(q)
                        stack.append(q)
                        grp.append(q)
        if len(grp) <= max_single:
            singles.extend(grp)
        else:
            gx = [g[0] for g in grp]
            gy = [g[1] for g in grp]
            clusters.append({'x': min(gx), 'y': min(gy), 'w': max(gx) - min(gx) + 1,
                             'h': max(gy) - min(gy) + 1, 'pixels': sorted(grp)})
    return sorted(singles), clusters


class _Mean:
    black = 0.0

    def __init__(self, cfa):
        self.cfa = cfa


def analyze(dark_files=(), flat_files=(), k=8.0, column_k=6.0, min_count=2, progress=None):
    """Combine several frames.  Hot pixels show only in (long) dark frames and dead ones only in flat frames, so the two
    kinds are judged separately: a pixel is reported if it is flagged in min_count dark or in min_count flat frames
    (in one, if there is only one).  Columns and rows are searched in the mean of all frames of a kind, where noise is lower.
    progress: called with (done, total) after each frame."""
    files = [(f, 'dark') for f in dark_files] + [(f, 'flat') for f in flat_files]
    if not files:
        raise ValueError('need at least one DNG')
    info = mask = None
    cols, rows, done = [], [], 0
    for kind, names in (('dark', dark_files), ('flat', flat_files)):
        if not names:
            continue
        votes = total = 0
        for f in names:
            img = RawImage(f) if isinstance(f, str) else f
            info = info or img
            if (img.width, img.height) != (info.width, info.height):
                raise ValueError(f'{f}: {img.width}x{img.height}, the other files have {info.width}x{info.height}')
            votes = votes + detect_pixels(img, kind, k).astype(np.uint8)
            total = total + (img.cfa.astype(np.float32) - img.black)
            done += 1
            if progress:
                progress(done, len(files))
        found = votes >= min(min_count, len(names))
        mask = found if mask is None else mask | found
        mean = _Mean(total / len(names))
        cols += detect_columns(mean, kind, column_k)
        rows += detect_rows(mean, kind, column_k)
    # remove pixels that belong to detected lines
    cols = _merge_segments(cols, gap=16)
    rows = _merge_segments(rows, gap=16)
    for x, a, b in cols:
        mask[a:b + 1, x] = False
    for y, a, b in rows:
        mask[y, a:b + 1] = False
    singles, clusters = clusters_from_mask(mask)
    full_cols = [c for c in cols if c[1] == 0 and c[2] == info.height - 1]
    full_rows = [r for r in rows if r[1] == 0 and r[2] == info.width - 1]
    return {
        'camera': {'make': info.make, 'model': info.model, 'serial': info.serial,
                   'width': info.width, 'height': info.height,
                   'active_area': info.active_area, 'crop_origin': info.crop_origin,
                   'crop_size': info.crop_size},
        'frames': [f if isinstance(f, str) else repr(f) for f, _ in files],
        'settings': {'k': k, 'column_k': column_k, 'min_count': min_count},
        'pixels': [list(p) for p in singles],
        'columns': [c[0] for c in full_cols],
        'column_segments': [list(c) for c in cols if c not in full_cols],
        'rows': [r[0] for r in full_rows],
        'row_segments': [list(r) for r in rows if r not in full_rows],
        'clusters': clusters,
    }
