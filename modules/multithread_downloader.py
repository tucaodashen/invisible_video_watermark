"""Each download owns its parts. Never resume across releases."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from PySide6.QtCore import QObject, Signal
import requests

from updater.aoba_updater import verify


class MultiThreadDownloader(QObject):
    progress_updated = Signal(float)
    download_finished = Signal(bool, str, str)

    def __init__(self, url, target_filepath, digest, thread_count=4):
        super().__init__()
        self.url = url
        self.target = Path(target_filepath)
        self.digest = digest
        self.count = max(1, thread_count)
        self.cancel = threading.Event()
        self.lock = threading.Lock()
        self.thread = None

    def _fetch(self, path, start, end, total, etag):
        headers = {"Accept-Encoding": "identity"}
        if etag:
            headers.update({"Range": f"bytes={start}-{end}", "If-Range": etag})
        with requests.get(self.url, stream=True, headers=headers, timeout=30) as r:
            r.raise_for_status()
            if etag:
                if (
                    r.status_code != 206
                    or r.headers.get("Content-Range") != f"bytes {start}-{end}/{total}"
                    or r.headers.get("ETag", etag) != etag
                ):
                    raise ValueError("分段下载版本或范围不匹配")
            elif r.status_code != 200:
                raise ValueError("未返回完整文件")
            with path.open("xb") as out:
                for data in r.iter_content(256 * 1024):
                    if self.cancel.is_set():
                        raise InterruptedError("已取消下载")
                    out.write(data)
                    if out.tell() > end - start + 1:
                        raise ValueError("下载内容超出预期")
                    with self.lock:
                        self.received += len(data)
                        percent = self.received * 100 / total
                    self.progress_updated.emit(percent)
                if out.tell() != end - start + 1:
                    raise ValueError("下载不完整")

    def _download(self):
        self.received = 0
        with requests.head(self.url, allow_redirects=True, timeout=10) as response:
            response.raise_for_status()
            total = int(response.headers["Content-Length"])
            if total <= 0:
                raise ValueError("文件为空")
            etag = response.headers.get("ETag", "")
            if response.headers.get("Accept-Ranges") != "bytes" or etag.startswith("W/"):
                etag = ""
        count = min(total, self.count) if etag else 1
        self.target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.target.parent) as tmp:
            parts = [Path(tmp) / str(i) for i in range(count)]
            with ThreadPoolExecutor(count) as pool:
                jobs = [
                    pool.submit(
                        self._fetch, part, total * i // count, total * (i + 1) // count - 1, total, etag
                    )
                    for i, part in enumerate(parts)
                ]
                for job in jobs:
                    job.result()
            complete = Path(tmp) / "release.zip"
            with complete.open("w+b") as out:
                for part in parts:
                    with part.open("rb") as src:
                        import shutil

                        shutil.copyfileobj(src, out)
                out.seek(0)
                verify(out, self.digest)
            if self.cancel.is_set():
                raise InterruptedError("已取消下载")
            os.replace(complete, self.target)

    def _run_download(self):
        try:
            self._download()
        except Exception as exc:
            self.download_finished.emit(False, str(self.target), str(exc))
        else:
            self.download_finished.emit(True, str(self.target), "")

    def start_download(self):
        if self.thread and self.thread.is_alive():
            return
        self.cancel.clear()
        self.thread = threading.Thread(target=self._run_download, daemon=True)
        self.thread.start()

    def stop_download(self):
        self.cancel.set()
