"""What the strict SD-card procedure needs from the operating system.  One backend per system."""
import dataclasses
import os


@dataclasses.dataclass
class Volume:
    id: str                 # how the backend finds it again (device node, drive letter, folder)
    path: str               # where it is mounted now
    label: str = ''
    filesystem: str = ''    # 'FAT12', 'FAT16', 'FAT32', 'exFAT', 'NTFS', ...
    size: int = 0           # bytes
    removable: bool = False
    system: bool = False    # system disk or a fixed internal disk
    partitions: int = None  # partitions on the whole disk; None: unknown
    readonly: bool = False
    device: str = ''        # whole disk, for display and ejecting
    bus: str = ''

    def as_dict(self):
        return dataclasses.asdict(self)


class Backend:
    name = 'base'
    remount_required = True     # the uncached read alone is not trusted; unmount first

    def volumes(self):
        """Candidate cards: removable volumes only, never system disks."""
        raise NotImplementedError

    def find(self, vid):
        for v in self.volumes():
            if v.id == vid:
                return v
        return None

    def sync_file(self, f):
        """Make sure the file's data and size are on the medium, not only in a cache."""
        f.flush()
        os.fsync(f.fileno())

    def sync_dir(self, path):
        """Make sure a directory change (create, rename, delete) is on the medium, where the system allows it."""
        try:
            fd = os.open(path, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)

    def read_uncached(self, path) -> bytes:
        """Read a file from the medium, not from the system's cache."""
        raise NotImplementedError

    def remount(self, vol) -> Volume:
        """Unmount and mount again, so that nothing of the card stays in the cache.  Returns the volume as mounted now."""
        raise NotImplementedError

    def eject(self, vol):
        raise NotImplementedError

    def set_label(self, vol, label):
        """Rename the volume (best effort)."""
        return False

    def prepare_volume(self, vol):
        """Ask the system not to index or log the card (best effort)."""

    def junk(self, vol, names):
        """Files the system made beside ours, which must go: [path]."""
        out = []
        for n in names:
            p = os.path.join(vol.path, '._' + n)
            if os.path.exists(p):
                out.append(p)
        return out
