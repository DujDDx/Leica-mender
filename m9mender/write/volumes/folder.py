"""A folder that stands in for a card: for tests, for the simulated camera, and for "only make the files"."""
import os

from .base import Backend, Volume


class FolderBackend(Backend):
    name = 'folder'

    def __init__(self, *folders, fail_at=None, filesystem='FAT32', size=8 << 30, removable=True, partitions=1):
        self.folders = list(folders)
        self.fail_at, self.calls = fail_at, []
        self.ejected = set()
        self.props = dict(filesystem=filesystem, size=size, removable=removable, partitions=partitions)

    def _step(self, what):
        """Fault injection: raise at the n-th operation, as if the card had been pulled out or the program had crashed."""
        self.calls.append(what)
        if self.fail_at is not None and len(self.calls) == self.fail_at:
            raise OSError(f'simulated failure at {what}')

    def volumes(self):
        return [Volume(id=f, path=f, label=os.path.basename(f).upper()[:11], device=f, **self.props)
                for f in self.folders if os.path.isdir(f)]

    def sync_file(self, f):
        self._step('sync_file')
        super().sync_file(f)

    def sync_dir(self, path):
        self._step('sync_dir')
        super().sync_dir(path)

    def read_uncached(self, path):
        self._step('read')
        with open(path, 'rb') as f:
            return f.read()

    def remount(self, vol):
        self._step('remount')
        return vol

    def eject(self, vol):
        self._step('eject')
        self.ejected.add(vol.id)
