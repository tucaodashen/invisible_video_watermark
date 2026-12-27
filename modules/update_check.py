import platform
import sys
from BasicSystem.paths import data_path
import re
import requests
from BasicSystem import const


def can_install(root):
    return (
        sys.platform == "win32"
        and platform.machine().lower() in {"amd64", "x86_64"}
        and data_path("download").parent == root
    )


def version(tag):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:[-_][\w.-]+)?", tag or "")
    if not match:
        raise ValueError("无效版本号")
    return tuple(map(int, match.groups()))


def latest(ignore="", *, metadata_only=False):
    base = f"https://github.com/{const.owner}/{const.name}/releases/download/"
    response = requests.get(
        f"https://api.github.com/repos/{const.owner}/{const.name}/releases/latest", timeout=10
    )
    response.raise_for_status()
    data = response.json()
    tag = data["tag_name"]
    if version(tag) <= version(const.__version__) or tag == ignore.strip():
        return None
    if metadata_only:
        return [tag, data.get("body") or "", None]
    for asset in data.get("assets", []):
        url = asset.get("browser_download_url")
        digest = asset.get("digest") or ""
        if (
            asset.get("name") == "Windows_amd64.zip"
            and url == f"{base}{tag}/Windows_amd64.zip"
            and re.fullmatch("sha256:[0-9a-f]{64}", digest)
        ):
            return [tag, data.get("body") or "", (url, digest)]
    raise ValueError("缺少已校验的 Windows 更新包")
