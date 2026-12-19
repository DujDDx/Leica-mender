"""PWAD archives, the container format of the camera's calibration data.

    0x00 'PWAD'   0x04 u32 number of members   0x08 u32 offset of the directory (always 12)
    directory: per member u32 offset, u32 size, 8 bytes name (NUL padded)

The camera reads nested archives with 32-bit loads, so every member must start on a 4-byte boundary.
"""
import struct

from ..errors import MenderError


def is_pwad(buf: bytes) -> bool:
    if len(buf) < 12 or buf[:4] != b'PWAD':
        return False
    count, directory = struct.unpack_from('<II', buf, 4)
    return directory == 12 and 12 + 16 * count <= len(buf)


def entries(buf: bytes):
    """[(name, offset, size)] in directory order.  MenderError if the directory is damaged."""
    if not is_pwad(buf):
        raise MenderError('chip.not_pwad')
    count = struct.unpack_from('<I', buf, 4)[0]
    out = []
    for i in range(count):
        off, size, raw = struct.unpack_from('<II8s', buf, 12 + 16 * i)
        name = raw.split(b'\0', 1)[0]
        if not name or not name.isalnum() or off < 12 + 16 * count or off + size > len(buf):
            raise MenderError('chip.entry', index=i)
        out.append((name.decode('ascii'), off, size))
    names = [n for n, _, _ in out]
    for n in names:
        if names.count(n) > 1:
            raise MenderError('chip.duplicate', name=n)
    return out


def members(buf: bytes):
    """[(name, bytes)] in directory order."""
    return [(name, bytes(buf[off:off + size])) for name, off, size in entries(buf)]


def build(items) -> bytes:
    """Archive with its directory at 12, members in this order, each on a 4-byte boundary, nothing after the last one."""
    items = list(items)
    head = bytearray(b'PWAD' + struct.pack('<II', len(items), 12))
    off = 12 + 16 * len(items)
    body = bytearray()
    for name, blob in items:
        body += b'\0' * (-(off + len(body)) % 4)
        raw = name.encode('ascii')
        if not 1 <= len(raw) <= 8:
            raise ValueError(f'member name must have 1 to 8 characters: {name!r}')
        head += struct.pack('<II8s', off + len(body), len(blob), raw)
        body += blob
    return bytes(head + body)


def end_of_data(buf: bytes) -> int:
    """End of the last member (or of the directory)."""
    ents = entries(buf)
    return max([12 + 16 * len(ents)] + [off + size for _, off, size in ents])


def replace(buf: bytes, name: str, new: bytes, fixed_size: int = None, fill: int = None) -> bytes:
    """The archive with member `name` replaced by `new`, changing nothing else that matters.

    Members behind it move by the change in length, rounded to keep them on 4-byte boundaries; their bytes, the directory
    order and everything in front of the member stay exactly as they were.  Padding behind the member must be zero.

    fixed_size: the archive fills exactly this many bytes (the chip without its CRC word); the unused space behind the
    last member must then be one repeated byte, which is kept.  Otherwise the archive ends with its last member."""
    ents = entries(buf)
    found = [e for e in ents if e[0] == name]
    if not found:
        raise MenderError('chip.layout', detail=f'no member {name}')
    _, off, size = found[0]
    if off % 4:
        raise MenderError('chip.layout', detail=f'{name} is not aligned')
    end = end_of_data(buf)
    later = sorted(o for _, o, _ in ents if o > off)
    for n, o, s in ents:
        if n != name and o < off + size and off < o + s:
            raise MenderError('chip.layout', detail=f'{n} overlaps {name}')
        if n != name and s and o % 4:
            raise MenderError('chip.layout', detail=f'{n} is not aligned')
    old_next = later[0] if later else off + size
    if any(buf[off + size:old_next]):
        raise MenderError('chip.layout', detail=f'padding behind {name} is not empty')
    new_next = off + len(new) + (-len(new) % 4 if later else 0)
    delta = new_next - old_next
    head = bytearray(buf[:off])
    for i, (n, o, s) in enumerate(ents):
        at = 12 + 16 * i
        if n == name:
            struct.pack_into('<I', head, at + 4, len(new))
        elif o > off:
            struct.pack_into('<I', head, at, o + delta)
    gap = new + b'\0' * (new_next - off - len(new))
    out = bytes(head) + gap + bytes(buf[old_next:end])
    if fixed_size is None:
        return out
    if len(buf) != fixed_size:
        raise ValueError('archive does not have the fixed size')
    pad_end = min(end + (-end % 4), fixed_size)
    if any(buf[end:pad_end]):
        raise MenderError('chip.layout', detail='padding behind the last member is not empty')
    tail = buf[pad_end:fixed_size]
    if tail and tail != tail[:1] * len(tail):
        raise MenderError('chip.layout', detail='the unused space is not empty')
    value = tail[:1] or (bytes([fill]) if fill is not None else b'\0')
    out += b'\0' * (-len(out) % 4)
    if len(out) > fixed_size:
        raise MenderError('chip.too_large')
    return out + value * (fixed_size - len(out))
