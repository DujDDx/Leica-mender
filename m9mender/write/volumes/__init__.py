"""Operating-system layer for SD cards."""
import sys

from .base import Backend, Volume  # noqa: F401
from .folder import FolderBackend  # noqa: F401


def system_backend() -> Backend:
    if sys.platform == 'darwin':
        from .macos import MacBackend
        return MacBackend()
    if sys.platform == 'win32':
        from .windows import WindowsBackend
        return WindowsBackend()
    from .linux import LinuxBackend
    return LinuxBackend()
