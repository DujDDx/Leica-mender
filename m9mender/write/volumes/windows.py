"""Windows: Win32 calls through ctypes (no extra packages).

Finding cards: removable drive letters, file system and size from GetVolumeInformation / GetDiskFreeSpaceEx, partitions
of the whole disk from IOCTL_DISK_GET_DRIVE_LAYOUT_EX.  Writing: os.fsync, which calls FlushFileBuffers.  Reading back:
FILE_FLAG_NO_BUFFERING, which bypasses the system cache.  Ejecting: lock, dismount, eject (Microsoft KB 165721).
"""
import ctypes
import os
import string
import time
from ctypes import wintypes as wt

from ...errors import MenderError
from .base import Backend, Volume

k32 = ctypes.WinDLL('kernel32', use_last_error=True)

DRIVE_REMOVABLE = 2
GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
FILE_SHARE_READ, FILE_SHARE_WRITE = 1, 2
OPEN_EXISTING = 3
FILE_FLAG_NO_BUFFERING = 0x20000000
FILE_READ_ONLY_VOLUME = 0x80000
INVALID_HANDLE = ctypes.c_void_p(-1).value
IOCTL_STORAGE_GET_DEVICE_NUMBER = 0x2D1080
IOCTL_STORAGE_QUERY_PROPERTY = 0x2D1400
IOCTL_DISK_GET_DRIVE_LAYOUT_EX = 0x70050
IOCTL_STORAGE_MEDIA_REMOVAL = 0x2D4804
IOCTL_STORAGE_EJECT_MEDIA = 0x2D4808
FSCTL_LOCK_VOLUME, FSCTL_UNLOCK_VOLUME, FSCTL_DISMOUNT_VOLUME = 0x90018, 0x9001C, 0x90020
MEM_COMMIT, MEM_RESERVE, MEM_RELEASE, PAGE_READWRITE = 0x1000, 0x2000, 0x8000, 4
SEM_FAILCRITICALERRORS = 1
BUSES = {7: 'USB', 0xC: 'SD', 0xD: 'MMC', 0xB: 'SATA', 0x11: 'NVMe', 0x3: 'ATA', 0x8: 'RAID'}
CHUNK = 1 << 20

k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                                ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.DeviceIoControl.restype = wt.BOOL
k32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.ReadFile.restype = wt.BOOL
k32.GetDriveTypeW.argtypes = [wt.LPCWSTR]
k32.GetDriveTypeW.restype = wt.UINT
k32.GetVolumeInformationW.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD),
                                      ctypes.POINTER(wt.DWORD), wt.LPWSTR, wt.DWORD]
k32.GetDiskFreeSpaceExW.argtypes = [wt.LPCWSTR, ctypes.POINTER(ctypes.c_ulonglong), ctypes.POINTER(ctypes.c_ulonglong),
                                    ctypes.POINTER(ctypes.c_ulonglong)]
k32.GetDiskFreeSpaceW.argtypes = [wt.LPCWSTR] + [ctypes.POINTER(wt.DWORD)] * 4
k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
k32.VirtualAlloc.restype = ctypes.c_void_p
k32.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
k32.SetVolumeLabelW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
k32.GetLogicalDrives.restype = wt.DWORD
k32.SetErrorMode(SEM_FAILCRITICALERRORS)       # no "insert a disk" dialogs for empty card readers


def _error(what):
    return MenderError('sd.platform', detail=f'{what}: {ctypes.FormatError(ctypes.get_last_error())}')


def _open(path, access=0, flags=0):
    h = k32.CreateFileW(path, access, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, flags, None)
    if h in (None, INVALID_HANDLE):
        raise _error(f'open {path}')
    return h


def _ioctl(h, code, inbuf=None, outsize=0):
    out = ctypes.create_string_buffer(outsize) if outsize else None
    n = wt.DWORD()
    ok = k32.DeviceIoControl(h, code, inbuf, len(inbuf) if inbuf else 0, out, outsize, ctypes.byref(n), None)
    if not ok:
        raise _error(f'DeviceIoControl {code:#x}')
    return out.raw[:n.value] if out else b''


def _disk_facts(letter):
    """(partitions on the whole disk or None, bus name, removable media flag)."""
    parts, bus, removable = None, '', False
    try:
        h = _open(f'\\\\.\\{letter}:')
    except MenderError:
        return parts, bus, removable
    try:
        number = int.from_bytes(_ioctl(h, IOCTL_STORAGE_GET_DEVICE_NUMBER, outsize=12)[4:8], 'little')
        desc = _ioctl(h, IOCTL_STORAGE_QUERY_PROPERTY, bytes(12), 1024)
        removable = bool(desc[10])
        bus = BUSES.get(int.from_bytes(desc[28:32], 'little'), '')
    except MenderError:
        return parts, bus, removable
    finally:
        k32.CloseHandle(h)
    try:
        h = _open(f'\\\\.\\PhysicalDrive{number}')
        try:
            layout = _ioctl(h, IOCTL_DISK_GET_DRIVE_LAYOUT_EX, outsize=48 + 144 * 128)
        finally:
            k32.CloseHandle(h)
        count = int.from_bytes(layout[4:8], 'little')
        used = [i for i in range(count) if int.from_bytes(layout[48 + 144 * i + 16:48 + 144 * i + 24], 'little') > 0]
        parts = max(1, len(used))
    except MenderError:
        pass
    return parts, bus, removable


class WindowsBackend(Backend):
    name = 'windows'
    remount_required = False        # FILE_FLAG_NO_BUFFERING reads from the card itself

    def volumes(self):
        system = (os.environ.get('SystemDrive') or 'C:')[0].upper()
        mask, out = k32.GetLogicalDrives(), []
        for i, letter in enumerate(string.ascii_uppercase):
            if not mask >> i & 1 or letter == system:
                continue
            root = f'{letter}:\\'
            if k32.GetDriveTypeW(root) != DRIVE_REMOVABLE:
                continue
            label, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
            flags = wt.DWORD()
            if not k32.GetVolumeInformationW(root, label, 261, None, None, ctypes.byref(flags), fs, 261):
                continue        # no card in the reader
            total = ctypes.c_ulonglong()
            k32.GetDiskFreeSpaceExW(root, None, ctypes.byref(total), None)
            parts, bus, _ = _disk_facts(letter)
            out.append(Volume(id=letter, path=root, label=label.value, filesystem=fs.value, size=total.value,
                              removable=True, system=False, partitions=parts,
                              readonly=bool(flags.value & FILE_READ_ONLY_VOLUME), device=f'{letter}:', bus=bus))
        return out

    def sync_dir(self, path):
        pass        # directory handles cannot be flushed without administrator rights; the files are flushed one by one

    def read_uncached(self, path):
        spc, bps, free, total = (wt.DWORD() for _ in range(4))
        root = os.path.splitdrive(os.path.abspath(path))[0] + '\\'
        if not k32.GetDiskFreeSpaceW(root, ctypes.byref(spc), ctypes.byref(bps), ctypes.byref(free), ctypes.byref(total)):
            raise _error('sector size')
        chunk = max(CHUNK // bps.value, 1) * bps.value
        size = os.path.getsize(path)
        buf = k32.VirtualAlloc(None, chunk, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)     # page aligned, as the flag needs
        if not buf:
            raise _error('memory')
        h = _open(path, GENERIC_READ, FILE_FLAG_NO_BUFFERING)
        try:
            data = bytearray()
            while True:
                n = wt.DWORD()
                if not k32.ReadFile(h, buf, chunk, ctypes.byref(n), None):
                    raise _error(f'read {path}')
                data += ctypes.string_at(buf, n.value)
                if n.value < chunk:
                    break
            return bytes(data[:size])
        finally:
            k32.CloseHandle(h)
            k32.VirtualFree(buf, 0, MEM_RELEASE)

    def _locked(self, vol):
        h = _open(f'\\\\.\\{vol.id}:', GENERIC_READ | GENERIC_WRITE)
        for _ in range(20):
            try:
                _ioctl(h, FSCTL_LOCK_VOLUME)
                return h
            except MenderError:
                time.sleep(.5)
        k32.CloseHandle(h)
        raise MenderError('sd.eject', detail='the card is in use by another program (Explorer, antivirus?)')

    def remount(self, vol):
        h = self._locked(vol)
        try:
            _ioctl(h, FSCTL_DISMOUNT_VOLUME)
            _ioctl(h, FSCTL_UNLOCK_VOLUME)
        finally:
            k32.CloseHandle(h)
        for _ in range(20):         # mounted again at the next access
            v = self.find(vol.id)
            if v:
                return v
            time.sleep(.5)
        raise MenderError('sd.remount', detail=vol.id)

    def eject(self, vol):
        h = self._locked(vol)
        try:
            _ioctl(h, FSCTL_DISMOUNT_VOLUME)
            _ioctl(h, IOCTL_STORAGE_MEDIA_REMOVAL, b'\0')
            _ioctl(h, IOCTL_STORAGE_EJECT_MEDIA)
        finally:
            k32.CloseHandle(h)

    def set_label(self, vol, label):
        return bool(k32.SetVolumeLabelW(vol.path, label))
