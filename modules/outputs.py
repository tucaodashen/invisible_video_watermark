"""Publish only complete outputs. The staging directory must share a filesystem."""

import errno
import os
import shutil
from pathlib import Path


def destination(folder, name):
    if not name or name in (".", "..") or any(c in name for c in "/\\:\x00"):
        raise ValueError("无效输出名")
    root = Path(folder).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root / name


def publish(paths, root):
    """Exclusive creation guards against concurrent jobs and pre-existing inputs."""
    created = []
    try:
        for src in paths:
            target = destination(root, src.name)
            try:
                os.link(src, target)
            except OSError as exc:
                if exc.errno not in (errno.EPERM, errno.ENOTSUP, errno.EXDEV, errno.ENOSYS) and getattr(
                    exc, "winerror", None
                ) not in (1, 50):
                    raise
                # FAT and some network shares cannot link. Still refuse to overwrite.
                with src.open("rb") as source, target.open("xb") as output:
                    created.append(target)
                    shutil.copyfileobj(source, output)
            else:
                created.append(target)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return created
