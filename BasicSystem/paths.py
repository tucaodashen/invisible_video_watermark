"""Mutable data for portable and read-only installations."""

from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile


@lru_cache(maxsize=8)
def _data_root(root):
    if not any(p.suffix.lower() == ".app" for p in root.parents):
        try:
            with NamedTemporaryFile(dir=root):
                return root
        except OSError:
            pass

    from PySide6.QtCore import QStandardPaths

    location = QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
    if not location:
        raise OSError("无法定位用户数据目录")
    folder = Path(location)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def data_path(name):
    return _data_root(Path.cwd()) / name
