"""The defect table BLEMISH: parse, check against the firmware's limits, build, and add newly found defects.

Layout (little-endian).  The meaning of the records was confirmed by running the camera's own correction code
(CorrectionBlemishes on the BF561, firmware 1.216; the same in 1.202 and 1.210) on synthetic images:

  off  type     field
  0x00 u16[3]   size of the table - 8, three times; the BF561 reads the third one as a u32 at 0x04
  0x06 u16      0
  0x08 u16[2]   version 1, 2 (the BF561 rejects anything else)
  0x0c u32      creation time (unix seconds)
  0x10 u16      number of pixels          A {u16 x, y}
  0x12 u16      number of columns         B {u16 x, y0, y1}      column x, rows y0..y1 inclusive
  0x14 u16      number of double columns  C {u16 x, y0, y1}      columns x and x+1
  0x16 u16      number of rows            D {u16 y, x0, x1}      row y, columns x0..x1 (a horizontal line)
  0x18 u16      number of clusters        E {u16 x, y, w, h, u16 mask[ceil(w*h/16)]}  bit i = pixel (x + i%w, y + i//w)
  0x1a ..0x27   kept as found in the camera's own table (0x40, 0, 0xCD padding in the known tables)
  0x28 ...      records, in the order above

Coordinates are sensor coordinates, 0-based, 5268 x 3516.  The DNG is the 5216 x 3472 part that starts at (26, 22):
sensor = DNG + (26, 22).  Derived from the firmware; not yet confirmed with a DNG of a real camera.
"""
import struct
import time

from ..errors import MenderError, problem

HDR = 0x28
SENSOR_W, SENSOR_H = 5268, 3516
DNG_W, DNG_H = 5216, 3472
DNG_X, DNG_Y = 26, 22

REC = [('pixels', ('x', 'y')),
       ('columns', ('x', 'y0', 'y1')),
       ('double_columns', ('x', 'y0', 'y1')),
       ('rows', ('y', 'x0', 'x1')),
       ('clusters', ('x', 'y', 'w', 'h'))]
KINDS = [n for n, _ in REC]
META = ('size', 'version', 'subversion', 'created', 'created_str', 'header')

MARGIN = 4                  # defects closer to the edge are skipped by the firmware
REACH = 4                   # the correction of a defect looks at pixels up to this far away
MAX_TABLE = 0x10000         # LoadBlemish on the BF547
MAX_CLUSTER_PIXELS = 42     # fixed list in the BF561's scratch memory; more overruns it
MAX_CLUSTER_AREA = 42 * 42  # (w rounded up to even + 8) * (h + 8), work map in the same memory
MAX_RECORDS_CLUSTERS = 2000     # bytes of all records except pixels, if there are clusters (scratch follows)
MAX_RECORDS = 0x8000            # the same without clusters (size of the L1 buffer)
DEFAULT_HEADER_TAIL = struct.pack('<HI', 0x40, 0) + b'\xcd' * 8     # bytes 0x1a..0x27


def mask_words(w, h):
    return (w * h + 15) // 16


def cluster(points):
    """Cluster record for a list of (x, y) defect pixels."""
    x0, y0 = min(p[0] for p in points), min(p[1] for p in points)
    w, h = max(p[0] for p in points) - x0 + 1, max(p[1] for p in points) - y0 + 1
    mask = [0] * mask_words(w, h)
    for x, y in points:
        i = (y - y0) * w + x - x0
        mask[i // 16] |= 1 << i % 16
    return {'x': x0, 'y': y0, 'w': w, 'h': h, 'mask': mask}


def cluster_points(c):
    return [(c['x'] + i % c['w'], c['y'] + i // c['w']) for i in range(c['w'] * c['h'])
            if c['mask'][i // 16] >> i % 16 & 1]


def records(tab):
    """Only the records of a table: {kind: [record, ...]}."""
    return {n: [dict(r) for r in tab.get(n, [])] for n in KINDS}


def parse(data: bytes) -> dict:
    data = bytes(data)
    if len(data) < HDR:
        raise MenderError('table.short')
    a, b, size, ver, sub, ts = struct.unpack_from('<HHIHHI', data, 0)
    if size + 8 != len(data):
        raise MenderError('table.size_field', said=size + 8, size=len(data))
    if a != b or a != size & 0xffff:
        raise MenderError('table.header')
    counts = struct.unpack_from('<5H', data, 0x10)
    out = {'size': size, 'version': ver, 'subversion': sub, 'created': ts,
           'created_str': time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(ts)),
           'header': data[0x1a:HDR].hex()}
    off = HDR
    try:
        for (name, fields), n in zip(REC, counts):
            out[name] = []
            for _ in range(n):
                r = dict(zip(fields, struct.unpack_from(f'<{len(fields)}H', data, off)))
                off += 2 * len(fields)
                if name == 'clusters':
                    k = mask_words(r['w'], r['h'])
                    r['mask'] = list(struct.unpack_from(f'<{k}H', data, off))
                    off += 2 * k
                out[name].append(r)
    except struct.error:
        raise MenderError('table.records') from None
    if off != len(data):
        raise MenderError('table.trailing', n=len(data) - off)
    return out


def _inside(v, n, size):
    """v .. v+n-1 with the margin the firmware wants."""
    return MARGIN <= v and v + n - 1 <= size - 1 - MARGIN


def record_bytes(tab):
    rec = 6 * sum(len(tab.get(n, [])) for n in ('columns', 'double_columns', 'rows'))
    return rec + sum(8 + 2 * len(r['mask']) for r in tab.get('clusters', []))


def total_bytes(tab):
    return HDR + 4 * len(tab.get('pixels', [])) + record_bytes(tab)


def validate(tab: dict) -> list:
    """Problems that would make the firmware crash, reject the table or skip a defect ([] = none found).
    Each problem is {'code', 'params', 'text'}."""
    bad = []
    unknown = set(tab) - set(KINDS) - set(META)
    if unknown:
        return [problem('table.unknown_keys', keys=sorted(unknown))]
    if (tab.get('version', 1), tab.get('subversion', 2)) != (1, 2):
        bad.append(problem('table.version'))
    for name, fields in REC:
        want = set(fields) | ({'mask'} if name == 'clusters' else set())
        for r in tab.get(name, []):
            if not isinstance(r, dict) or set(r) != want:
                return bad + [problem('table.fields', kind=name, record=r)]
            nums = [r[f] for f in fields]
            if name == 'clusters':
                if not isinstance(r['mask'], list):
                    return bad + [problem('table.value', kind=name, record=r)]
                nums += r['mask']
            if not all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 0xffff for v in nums):
                return bad + [problem('table.value', kind=name, record=r)]
    for r in tab.get('pixels', []):
        if not (_inside(r['x'], 1, SENSOR_W) and _inside(r['y'], 1, SENSOR_H)):
            bad.append(problem('table.pixel_edge', x=r['x'], y=r['y']))
    for name, n in (('columns', 1), ('double_columns', 2)):
        for r in tab.get(name, []):
            if not (_inside(r['x'], n, SENSOR_W) and r['y0'] <= r['y1'] < SENSOR_H):
                bad.append(problem('table.line_range', kind=name, pos=f"x {r['x']}", a=r['y0'], b=r['y1']))
    for r in tab.get('rows', []):
        if not (_inside(r['y'], 1, SENSOR_H) and r['x0'] <= r['x1'] < SENSOR_W):
            bad.append(problem('table.line_range', kind='rows', pos=f"y {r['y']}", a=r['x0'], b=r['x1']))
    cl = tab.get('clusters', [])
    for r in cl:
        w, h, x, y = r['w'], r['h'], r['x'], r['y']
        if not w or not h or len(r['mask']) != mask_words(w, h):
            bad.append(problem('table.cluster_mask', x=x, y=y))
            continue
        if w * h % 16 and r['mask'][-1] >> w * h % 16:
            bad.append(problem('table.cluster_bits', x=x, y=y))
        n = sum(bin(m).count('1') for m in r['mask'])
        if not 1 <= n <= MAX_CLUSTER_PIXELS:
            bad.append(problem('table.cluster_count', x=x, y=y, n=n))
        if (w + w % 2 + 8) * (h + 8) > MAX_CLUSTER_AREA:
            bad.append(problem('table.cluster_area', x=x, y=y, w=w, h=h))
        # the firmware wants one more free column on the right
        if not (_inside(x, w + 1, SENSOR_W) and _inside(y, h, SENSOR_H)):
            bad.append(problem('table.cluster_edge', x=x, y=y))
    rec = record_bytes(tab)
    limit = MAX_RECORDS_CLUSTERS if cl else MAX_RECORDS
    if rec > limit:
        bad.append(problem('table.record_bytes', n=rec, limit=limit))
    total = total_bytes(tab)
    if total > MAX_TABLE:
        bad.append(problem('table.total_bytes', n=total, limit=MAX_TABLE))
    return bad


def warnings(tab: dict) -> list:
    """Things worth knowing that do not block a write."""
    out = []
    for name in KINDS:
        seen = set()
        for r in tab.get(name, []):
            key = tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in r.items()))
            if key in seen:
                out.append(problem('table.duplicate', kind=name, record=r))
            seen.add(key)
    ys = sorted({r['y'] for r in tab.get('rows', [])})
    for a, b in zip(ys, ys[1:]):
        if b == a + 1:
            out.append(problem('warn.adjacent_rows', y=a, y1=b))
    return out


def stats(tab: dict) -> dict:
    cl = tab.get('clusters', [])
    return {'counts': {n: len(tab.get(n, [])) for n in KINDS},
            'record_bytes': record_bytes(tab), 'record_limit': MAX_RECORDS_CLUSTERS if cl else MAX_RECORDS,
            'total_bytes': total_bytes(tab), 'total_limit': MAX_TABLE}


def build(tab: dict, created: int = None, header: bytes = None) -> bytes:
    """Table bytes.  header: the camera's own table, whose bytes 0x1a..0x27 are kept."""
    bad = validate(tab)
    if bad:
        raise MenderError('table.cannot_store', detail='; '.join(p['text'] for p in bad[:10]))
    body = b''
    for name, fields in REC:
        for r in tab.get(name, []):
            vals = [r[f] for f in fields] + (r['mask'] if name == 'clusters' else [])
            body += struct.pack(f'<{len(vals)}H', *vals)
    n = HDR + len(body) - 8
    ts = int(created if created is not None else tab.get('created', time.time()))
    hdr = struct.pack('<4HHHI', n & 0xffff, n & 0xffff, n & 0xffff, n >> 16, 1, 2, ts)
    hdr += struct.pack('<5H', *[len(tab.get(name, [])) for name, _ in REC])
    if header is not None:
        tail = bytes(header[0x1a:HDR])
    elif 'header' in tab:
        tail = bytes.fromhex(tab['header'])
    else:
        tail = DEFAULT_HEADER_TAIL
    return hdr + tail + body


def check_roundtrip(data: bytes) -> dict:
    """Parse the camera's own table and make sure that it can be rebuilt byte for byte (else its layout is unknown)."""
    tab = parse(data)
    if build(tab, created=tab['created'], header=data) != bytes(data):
        raise MenderError('table.roundtrip')
    return tab


# ------------------------------------------------------------------ coverage
def covered_points(tab):
    """Every sensor pixel a table corrects (columns and rows as their pixels)."""
    pts = {(r['x'], r['y']) for r in tab.get('pixels', [])}
    for c in tab.get('clusters', []):
        pts.update(cluster_points(c))
    for name, n in (('columns', 1), ('double_columns', 2)):
        for r in tab.get(name, []):
            for i in range(n):
                pts.update((r['x'] + i, y) for y in range(r['y0'], r['y1'] + 1))
    for r in tab.get('rows', []):
        pts.update((x, r['y']) for x in range(r['x0'], r['x1'] + 1))
    return pts


def uncovered(base: dict, tab: dict) -> list:
    """Records of `base` with pixels that `tab` no longer corrects."""
    have = covered_points(tab)
    out = []
    for name in KINDS:
        for r in base.get(name, []):
            if not covered_points({name: [r]}) <= have:
                out.append((name, r))
    return out


# ------------------------------------------------------------------ detected defects -> table
def from_defects(d: dict, base: dict = None) -> dict:
    """Table records from the output of detect.analyze (DNG coordinates), added to the camera's existing table `base`.

    The camera corrects the defects it already knows before it writes the DNG, so they do not show up in photos: a table
    for a real camera must contain the old entries as well.  Defects already covered by `base` are not added again."""
    cam = d['camera']
    if (cam['width'], cam['height']) != (DNG_W, DNG_H):
        raise MenderError('table.dng_size', w=cam['width'], h=cam['height'])
    base = records(base or {})
    tab = records(base)
    have = covered_points(base)

    def sensor_range(a, b, n_dng, n_sensor, off):
        # a defect that reaches the edge of the DNG is assumed to go on to the edge of the sensor
        return (a + off if a else 0), (b + off if b < n_dng - 1 else n_sensor - 1)

    cols = [(x + DNG_X, 0, SENSOR_H - 1) for x in d.get('columns', [])]
    cols += [(x + DNG_X, *sensor_range(y0, y1, DNG_H, SENSOR_H, DNG_Y)) for x, y0, y1 in d.get('column_segments', [])]
    cols = [c for c in sorted(cols) if not all((c[0], y) in have for y in range(c[1], c[2] + 1))]
    while cols:
        x, y0, y1 = cols.pop(0)
        pair = [c for c in cols if c[0] == x + 1 and c[1] <= y1 and c[2] >= y0]
        if not pair:
            tab['columns'].append({'x': x, 'y0': y0, 'y1': y1})
            continue
        for c in pair:
            cols.remove(c)
            y0, y1 = min(y0, c[1]), max(y1, c[2])
        if any(c[0] == x + 2 and c[1] <= y1 and c[2] >= y0 for c in cols):
            raise MenderError('table.three_columns', x=x)
        tab['double_columns'].append({'x': x, 'y0': y0, 'y1': y1})
    rows = [(y + DNG_Y, 0, SENSOR_W - 1) for y in d.get('rows', [])]
    rows += [(y + DNG_Y, *sensor_range(x0, x1, DNG_W, SENSOR_W, DNG_X)) for y, x0, x1 in d.get('row_segments', [])]
    for y, x0, x1 in sorted(rows):
        if not all((x, y) in have for x in range(x0, x1 + 1)):
            tab['rows'].append({'y': y, 'x0': x0, 'x1': x1})

    new_cols = [(r['x'] + i, r['y0'], r['y1']) for name, n in (('columns', 1), ('double_columns', 2))
                for r in tab[name][len(base[name]):] for i in range(n)]
    groups = [[(p['x'], p['y'])] for p in tab['pixels']] + [cluster_points(c) for c in tab['clusters']]
    old = len(groups)
    lines = covered_points({k: tab[k] for k in ('columns', 'double_columns', 'rows')})
    fresh = lambda pts: [p for p in pts if p not in have and p not in lines]
    for x, y in d.get('pixels', []):
        g = fresh([(x + DNG_X, y + DNG_Y)])
        if g:
            groups.append(g)
    for c in d.get('clusters', []):
        g = fresh([(x + DNG_X, y + DNG_Y) for x, y in c['pixels']])
        if g:
            groups.append(g)
    all_cols = [(r['x'] + i, r['y0'], r['y1']) for name, n in (('columns', 1), ('double_columns', 2)) for r in tab[name] for i in range(n)]
    bad = []
    # First with neighbouring defects in common clusters, if that does not fit without
    for joined in (_join(groups, old, new_cols, all_cols), groups):
        out = dict(tab)
        out['pixels'] = [{'x': g[0][0], 'y': g[0][1]} for g in joined if len(g) == 1]
        out['clusters'] = [cluster(g) for g in joined if len(g) > 1]
        bad = validate(out)
        if not bad:
            return out
    raise MenderError('table.cannot_store', detail='; '.join(p['text'] for p in bad[:10]))


def _join(groups, old, new_cols, all_cols):
    """Join defects that are so close that the firmware would use one to correct the other.  It avoids only bad pixels of
    the same cluster.  A cluster next to a bad column also gets the nearby pixels of the column (the column record stays).
    groups: lists of points, the first `old` ones from the camera's table.  Those stay as they are unless something new is near."""
    at = {p: i for i, g in enumerate(groups) for p in g}
    near = range(-REACH, REACH + 1)
    out, done = [], set()

    def beside(points, cols):
        ys = [y for _, y in points]
        lo, hi = min(ys) - REACH, max(ys) + REACH
        xs = {x for x, _ in points}
        return [(x, y) for x, y0, y1 in cols if any(abs(x - v) <= REACH for v in xs)
                for y in range(max(lo, y0), min(hi, y1) + 1) if any(abs(x - u) <= REACH and abs(y - v) <= REACH for u, v in points)]

    for start in [*range(old, len(groups)), *range(old)]:
        if start in done:
            continue
        if start < old and not beside(groups[start], new_cols):
            done.add(start)
            out.append((start, groups[start]))
            continue
        done.add(start)
        todo, members = [start], []
        while todo:
            g = todo.pop()
            members.append(g)
            for x, y in groups[g]:
                for i in {at[x + dx, y + dy] for dx in near for dy in near if (x + dx, y + dy) in at} - done:
                    done.add(i)
                    todo.append(i)
        points = {p for g in members for p in groups[g]}
        points |= set(beside(points, all_cols))
        c = cluster(sorted(points))
        if len(points) > 1 and validate({'clusters': [c]}):     # too large: leave them apart
            out += [(g, groups[g]) for g in members]
        else:
            out.append((min(members), sorted(points)))
    return [g for _, g in sorted(out)]
