"""macOS: diskutil for finding, mounting and ejecting cards; F_FULLFSYNC and F_NOCACHE for writing and reading back."""
import fcntl
import os
import plistlib
import subprocess

from ...errors import MenderError
from .base import Backend, Volume

F_NOCACHE = 48
F_FULLFSYNC = 51
FILESYSTEMS = {'msdos': 'FAT', 'exfat': 'exFAT', 'ntfs': 'NTFS', 'apfs': 'APFS', 'hfs': 'HFS+'}


def diskutil(*args):
    r = subprocess.run(['/usr/sbin/diskutil', *args], capture_output=True, timeout=60)
    if r.returncode:
        raise MenderError('sd.platform', detail=(r.stderr or r.stdout).decode('utf-8', 'replace').strip())
    return r.stdout


def info(dev):
    return plistlib.loads(diskutil('info', '-plist', dev))


def fat_kind(i):
    name = i.get('FilesystemName', '') or ''
    for kind in ('FAT32', 'FAT16', 'FAT12'):
        if kind in name:
            return kind
    return FILESYSTEMS.get(i.get('FilesystemType', ''), i.get('FilesystemType', '') or name)


def volume_from(i, partitions):
    return Volume(id=i['DeviceIdentifier'], path=i.get('MountPoint', ''), label=i.get('VolumeName', '') or '',
                  filesystem=fat_kind(i), size=int(i.get('TotalSize') or i.get('Size') or 0),
                  removable=bool(i.get('RemovableMedia') or i.get('Removable') or i.get('Ejectable')),
                  system=bool(i.get('SystemImage')) or i.get('MountPoint') == '/' or bool(i.get('Internal') and not i.get('RemovableMedia')),
                  partitions=partitions, readonly=not i.get('WritableVolume', True),
                  device=i.get('ParentWholeDisk', i['DeviceIdentifier']), bus=i.get('BusProtocol', ''))


class MacBackend(Backend):
    name = 'macos'
    remount_required = True     # F_NOCACHE may still be served from pages already in the cache

    def volumes(self):
        listing = plistlib.loads(diskutil('list', '-plist', 'physical'))
        out = []
        for disk in listing.get('AllDisksAndPartitions', []):
            parts = disk.get('Partitions') or []
            mounted = [p for p in parts if p.get('MountPoint')]
            if disk.get('MountPoint'):        # card without partition table
                mounted, count = [disk], 1
            else:
                count = len([p for p in parts if p.get('Content') not in ('EFI',)])
            for p in mounted:
                try:
                    v = volume_from(info(p['DeviceIdentifier']), count)
                except MenderError:
                    continue
                if v.removable and not v.system:
                    out.append(v)
        return out

    def sync_file(self, f):
        f.flush()
        try:
            fcntl.fcntl(f.fileno(), F_FULLFSYNC)
        except OSError:
            os.fsync(f.fileno())

    def sync_dir(self, path):
        fd = os.open(path, os.O_RDONLY)
        try:
            fcntl.fcntl(fd, F_FULLFSYNC)
        except OSError:
            pass
        finally:
            os.close(fd)

    def read_uncached(self, path):
        fd = os.open(path, os.O_RDONLY)
        try:
            fcntl.fcntl(fd, F_NOCACHE, 1)
            chunks = []
            while True:
                b = os.read(fd, 1 << 20)
                if not b:
                    return b''.join(chunks)
                chunks.append(b)
        finally:
            os.close(fd)

    def remount(self, vol):
        diskutil('unmount', vol.id)
        diskutil('mount', vol.id)
        i = info(vol.id)
        return volume_from(i, vol.partitions)

    def eject(self, vol):
        diskutil('eject', vol.device or vol.id)

    def set_label(self, vol, label):
        try:
            diskutil('rename', vol.id, label)
            return True
        except MenderError:
            return False

    def prepare_volume(self, vol):
        # Spotlight leaves a card alone with this file; fseventsd does not log with .fseventsd/no_log
        for rel in ('.metadata_never_index', os.path.join('.fseventsd', 'no_log')):
            p = os.path.join(vol.path, rel)
            try:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                if not os.path.exists(p):
                    with open(p, 'wb') as f:
                        self.sync_file(f)
            except OSError:
                pass
