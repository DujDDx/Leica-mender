"""Linux (for development; the supported systems are macOS and Windows): lsblk, udisksctl, O_DIRECT."""
import json
import mmap
import os
import subprocess

from ...errors import MenderError
from .base import Backend, Volume


def run(*args):
    r = subprocess.run(list(args), capture_output=True, timeout=60)
    if r.returncode:
        raise MenderError('sd.platform', detail=(r.stderr or r.stdout).decode('utf-8', 'replace').strip())
    return r.stdout.decode('utf-8', 'replace')


class LinuxBackend(Backend):
    name = 'linux'
    remount_required = True

    def volumes(self):
        try:
            tree = json.loads(run('lsblk', '-J', '-b', '-o', 'NAME,PATH,MOUNTPOINT,FSTYPE,FSVER,LABEL,SIZE,RM,HOTPLUG,RO,TYPE,TRAN'))
        except (MenderError, OSError):
            return []
        out = []
        for disk in tree.get('blockdevices', []):
            kids = disk.get('children') or [disk]
            for p in kids:
                if not p.get('mountpoint') or p['mountpoint'] in ('/', '/boot', '/home'):
                    continue
                fs = {'vfat': (p.get('fsver') or 'FAT'), 'exfat': 'exFAT', 'ntfs': 'NTFS'}.get(p.get('fstype'), p.get('fstype') or '')
                if not (disk.get('rm') or disk.get('hotplug')):
                    continue
                out.append(Volume(id=p['path'], path=p['mountpoint'], label=p.get('label') or '', filesystem=fs,
                                  size=int(p.get('size') or 0), removable=True, partitions=len(disk.get('children') or [1]),
                                  readonly=bool(p.get('ro')), device=disk['path'], bus=disk.get('tran') or ''))
        return out

    def read_uncached(self, path):
        size = os.path.getsize(path)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_DIRECT)
        except (OSError, AttributeError):
            with open(path, 'rb') as f:
                os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                return f.read()
        try:
            chunk = 1 << 20
            buf, data = mmap.mmap(-1, chunk), bytearray()
            while True:
                n = os.readv(fd, [buf])
                data += buf[:n]
                if n < chunk:
                    return bytes(data[:size])
        finally:
            os.close(fd)

    def remount(self, vol):
        run('udisksctl', 'unmount', '-b', vol.id)
        run('udisksctl', 'mount', '-b', vol.id)
        return self.find(vol.id) or vol

    def eject(self, vol):
        run('udisksctl', 'unmount', '-b', vol.id)
        run('udisksctl', 'power-off', '-b', vol.device)
