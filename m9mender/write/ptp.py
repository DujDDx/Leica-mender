"""PTP (ISO 15740) over USB for the M9, restricted by a whitelist.

Allowed: GetDeviceInfo, OpenSession, CloseSession; Leica's vendor read 0x910A for the CCDDATA archive (type 5/7) and the
table in use (type 0x56); and Leica's vendor write 0x9109 for exactly one data type, 5/7 (the CCDDATA archive), through
write_ccddata() only.  The same write operation replaces firmware parts with other types (5/1 gui.ar, 5/4 luts.ar,
0x13 bf.ar, 0x11 fpga, 0x14 body, 4 app), so every other type is refused here, in code.
"""
import struct

from ..core import pwad
from ..errors import MenderError

COMMAND, DATA, RESPONSE, EVENT = 1, 2, 3, 4
GET_DEVICE_INFO, OPEN_SESSION, CLOSE_SESSION = 0x1001, 0x1002, 0x1003
READ_OPS = frozenset((GET_DEVICE_INFO, OPEN_SESSION, CLOSE_SESSION))
VENDOR_WRITE, VENDOR_READ = 0x9109, 0x910A
CCDDATA, TABLE_IN_USE = (5, 7), (0x56, 0)
VENDOR_READS = {CCDDATA: 0x3F000, TABLE_IN_USE: 0x10000}        # largest size the camera can answer
WRITABLE = CCDDATA                                                 # the only type that may ever be written
MAX_WRITE = 0x3F000
OK, SESSION_ALREADY_OPEN = 0x2001, 0x201E
RESPONSES = {0x2001: 'OK', 0x2002: 'GeneralError', 0x2003: 'SessionNotOpen', 0x2005: 'OperationNotSupported',
             0x2019: 'DeviceBusy', 0x201D: 'InvalidParameter', 0x201E: 'SessionAlreadyOpen',
             0x8E12: 'wrong size', 0x8E14: 'not supported', 0x8E20: 'failed or no data'}
LEICA_VID = 0x1A98
# The camera answers 0x9109 only after it has erased and rewritten its chip.  How long a real one takes is not known; the
# firmware itself waits up to 6.5 s for each erase or write command.  Giving up early would invite the user to pull the plug.
SLOW_MS = 180000


def pack_command(code, tid, params=()):
    params = list(params)[:5]
    return struct.pack('<IHHI', 12 + 4 * len(params), COMMAND, code, tid) + b''.join(struct.pack('<I', p & 0xFFFFFFFF) for p in params)


def parse_container(buf):
    length, kind, code, tid = struct.unpack_from('<IHHI', buf, 0)
    return kind, code, tid, buf[12:length]


def _string(d, o):
    n = d[o]
    o += 1
    return d[o:o + 2 * n].decode('utf-16-le', 'replace').rstrip('\0'), o + 2 * n


def parse_device_info(d):
    o = 8
    ext, o = _string(d, o)
    o += 2
    arrays = []
    for _ in range(5):
        n = struct.unpack_from('<I', d, o)[0]
        arrays.append(list(struct.unpack_from(f'<{n}H', d, o + 4)))
        o += 4 + 2 * n
    out = {'vendor_extension': ext, 'operations': arrays[0]}
    for key in ('manufacturer', 'model', 'version', 'serial'):
        out[key], o = _string(d, o) if o < len(d) else ('', o)
    return out


class Session:
    def __init__(self, transport):
        self.t, self.tid, self.open_ = transport, 1, False

    def _check(self, code, params):
        if code == VENDOR_READ:
            if len(params) != 3 or not 1 <= params[0] <= VENDOR_READS.get(tuple(params[1:]), 0):
                raise MenderError('usb.refused', op=f'{code:#06x} {params}')
        elif code not in READ_OPS:
            raise MenderError('usb.refused', op=f'{code:#06x}')

    def _send(self, code, params, data=None):
        tid = 0 if code == OPEN_SESSION else self.tid
        self.t.write(pack_command(code, tid, params))
        if data is not None:
            self.t.write_data(struct.pack('<IHHI', 12 + len(data), DATA, code, tid) + data)
        if code != OPEN_SESSION:
            self.tid += 1
        got = b''
        while True:
            kind, rcode, _, payload = parse_container(self.t.read_container(slow=code == VENDOR_WRITE))
            if kind == DATA:
                got += payload
            elif kind == RESPONSE:
                return rcode, got

    def transaction(self, code, params=()):
        params = list(params)
        self._check(code, params)
        return self._send(code, params)

    def ok(self, code, params=()):
        rc, data = self.transaction(code, params)
        if rc != OK:
            raise MenderError('usb.response', op=f'{code:#06x}', response=RESPONSES.get(rc, hex(rc)))
        return data

    def open(self):
        rc, _ = self.transaction(OPEN_SESSION, [1])
        if rc not in (OK, SESSION_ALREADY_OPEN):
            raise MenderError('usb.response', op='OpenSession', response=RESPONSES.get(rc, hex(rc)))
        self.open_ = True
        return self

    def close(self):
        if self.open_:
            try:
                self.transaction(CLOSE_SESSION)
            except Exception:
                pass
            self.open_ = False

    def device_info(self):
        return parse_device_info(self.ok(GET_DEVICE_INFO))

    def vendor_read(self, what, size=None):
        size = size or VENDOR_READS[what]
        data = self.ok(VENDOR_READ, [size, *what])
        if len(data) != size:
            raise MenderError('usb.protocol', detail=f'{len(data)} bytes instead of {size}')
        return data

    def read_ccddata(self):
        """(CCDDATA archive, table in use), each read twice and compared."""
        first = self.vendor_read(CCDDATA)
        try:
            n = pwad.end_of_data(first)
        except MenderError:
            raise MenderError('usb.protocol', detail='CCDDATA is not an archive') from None
        ccd = self.vendor_read(CCDDATA, n)
        if ccd != first[:n]:
            raise MenderError('usb.protocol', detail='two reads of CCDDATA differ')
        first = self.vendor_read(TABLE_IN_USE)
        n = struct.unpack_from('<I', first, 4)[0] + 8
        if not 0x28 <= n <= len(first):
            raise MenderError('usb.protocol', detail='bad size of the table in use')
        table = self.vendor_read(TABLE_IN_USE, n)
        if table != first[:n]:
            raise MenderError('usb.protocol', detail='two reads of the table differ')
        return ccd, table

    def write_ccddata(self, data: bytes):
        """The one write this program does: a CCDDATA archive with a defect table, as type 5/7."""
        if not pwad.is_pwad(data) or 'BLEMISH' not in dict(pwad.members(data)) or len(data) > MAX_WRITE:
            raise MenderError('usb.refused', op='0x9109 (not a CCDDATA archive)')
        if pwad.end_of_data(data) != len(data):
            raise MenderError('usb.refused', op='0x9109 (data after the archive)')
        try:
            rc, _ = self._send(VENDOR_WRITE, [len(data), *WRITABLE], data)
        except Exception as e:
            self.open_ = False          # leave a camera alone that may be writing: not even CloseSession
            raise MenderError('usb.uncertain', detail=str(e)) from e
        if rc != OK:
            raise MenderError('usb.response', op='0x9109', response=RESPONSES.get(rc, hex(rc)))


class LibusbTransport:
    """A real camera through pyusb and libusb.  On Windows the camera needs the WinUSB driver (see the user guide)."""

    def __init__(self, timeout_ms=10000):
        try:
            import usb.core
            import usb.util
        except ImportError:
            raise MenderError('usb.no_pyusb') from None
        self.usb, self.timeout = usb, timeout_ms
        try:
            found = list(usb.core.find(find_all=True, idVendor=LEICA_VID))
        except usb.core.NoBackendError:
            raise MenderError('usb.no_pyusb') from None
        dev = intf = None
        for d in found:
            for cfg in d:
                for i in cfg:
                    if i.bInterfaceClass == 6:
                        dev, intf, self.cfg = d, i, cfg
        if dev is None:
            raise MenderError('usb.no_camera')
        self.dev, self.intf = dev, intf
        try:
            try:
                if dev.is_kernel_driver_active(intf.bInterfaceNumber):
                    dev.detach_kernel_driver(intf.bInterfaceNumber)
            except (NotImplementedError, usb.core.USBError):
                pass
            try:
                dev.set_configuration(self.cfg.bConfigurationValue)
            except usb.core.USBError:
                pass
            usb.util.claim_interface(dev, intf.bInterfaceNumber)
        except usb.core.USBError as e:
            raise MenderError('usb.busy', detail=str(e)) from None
        u = usb.util
        bulk = lambda direction: u.find_descriptor(intf, custom_match=lambda e: u.endpoint_direction(e.bEndpointAddress) == direction
                                                   and u.endpoint_type(e.bmAttributes) == u.ENDPOINT_TYPE_BULK)
        self.ep_out, self.ep_in = bulk(u.ENDPOINT_OUT), bulk(u.ENDPOINT_IN)
        self.packet = self.ep_in.wMaxPacketSize

    def write(self, data):
        self.ep_out.write(data, self.timeout)

    def write_data(self, data):
        self.ep_out.write(data, self.timeout)
        if len(data) % self.ep_out.wMaxPacketSize == 0:
            self.ep_out.write(b'', self.timeout)        # zero-length packet ends the transfer

    def read_container(self, slow=False):
        size, timeout = max(self.packet, 512) * 64, SLOW_MS if slow else self.timeout
        buf = bytes(self.ep_in.read(size, timeout))
        if not buf:
            buf = bytes(self.ep_in.read(size, timeout))
        if len(buf) < 12:
            raise MenderError('usb.protocol', detail=f'short read ({len(buf)} bytes)')
        length = struct.unpack_from('<I', buf, 0)[0]
        while len(buf) < length:
            buf += bytes(self.ep_in.read(min(length - len(buf) + self.packet, 1 << 20), self.timeout))
        return buf

    def close(self):
        try:
            self.usb.util.release_interface(self.dev, self.intf.bInterfaceNumber)
            self.usb.util.dispose_resources(self.dev)
        except Exception:
            pass
