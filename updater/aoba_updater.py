"""Stage a verified release beside the current application. Never erase the old install."""

import argparse
import hashlib
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import sys
import tempfile
import zipfile


def verify(stream, digest):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest or ""):
        raise ValueError("缺少发布包 SHA-256")
    sha = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        sha.update(chunk)
    if "sha256:" + sha.hexdigest() != digest:
        raise ValueError("发布包校验失败")
    stream.seek(0)


def update(archive, digest, *, root=None):
    root = Path(root or Path(sys.argv[0]).resolve().parent).resolve()
    target = root / ("IVW-" + digest[-16:])
    with open(archive, "rb") as stream:
        verify(stream, digest)
        if target.exists():
            raise FileExistsError(target)
        with tempfile.TemporaryDirectory(dir=root, prefix=".ivw-") as tmp:
            stage = Path(tmp) / "release"
            stage.mkdir()
            with zipfile.ZipFile(stream) as package:
                for item in package.infolist():
                    path = PureWindowsPath(item.filename)
                    if (
                        path.anchor
                        or ".." in path.parts
                        or ":" in item.filename
                        or stat.S_ISLNK(item.external_attr >> 16)
                        or any(
                            p.endswith((" ", ".")) or PureWindowsPath(p).is_reserved()
                            for p in path.parts
                        )
                    ):
                        raise ValueError("非法更新路径")
                    dest = stage.joinpath(*path.parts)
                    if item.is_dir():
                        dest.mkdir(parents=True, exist_ok=True)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with package.open(item) as source, dest.open("xb") as out:
                        shutil.copyfileobj(source, out)
            if not ((stage / "IVW_Omicron.exe").is_file() and (stage / "assets").is_dir()):
                raise ValueError("发布包缺少程序或资源")
            for name in ("setting.json", "preset"):
                src = root / name
                if src.is_file():
                    shutil.copy2(src, stage / name)
                elif src.is_dir():
                    shutil.copytree(src, stage / name, dirs_exist_ok=True)
            os.rename(stage, target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive")
    parser.add_argument("digest")
    args = parser.parse_args()
    print(update(args.archive, args.digest))
