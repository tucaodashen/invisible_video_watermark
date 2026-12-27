import multiprocessing
import os
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from BasicSystem import log_client, paths
from modules import image_io, update_check
from modules.LogProcessor import LogProcessor


@pytest.fixture
def session(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    log_client.close_session()
    yield
    log_client.close_session()


def test_local_log_thread_safety_and_report(session, monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("logging attempted network or process access")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(multiprocessing.process.BaseProcess, "start", forbidden)

    def write(i):
        path = log_client.session_log()
        log_client.get_logger("main").info(f"记录 {i}\n下一行|消息")
        return path

    with ThreadPoolExecutor(6) as pool:
        files = set(pool.map(write, range(40)))
    assert files == {log_client.start_session()}
    path = files.pop()
    assert path.parent == tmp_path / "logs"
    log_client.get_logger("ProcessUnit:ProcessUnit:样本.mov").success("嵌入完成")
    log_client.get_logger("ExtractUnit:ExtractUnit:样本.mov").error("提取失败")
    report = LogProcessor(path)
    assert report.get_all_embed_task() == report.get_all_extract_task() == ["样本.mov"]
    assert len(report.output_main_process_logs(["info"])) == 40
    assert len(report.output_process_unit_logs("样本.mov", ["success"], 0)) == 1
    assert len(report.output_extract_unit_logs("样本.mov", ["error"], 0)) == 1
    assert len(path.read_text(encoding="utf8").splitlines()) == 42
    log_client.close_session()
    assert log_client.start_session() != path


def test_viewer_incremental_reopen_and_rotation(tmp_path):
    from GUI.log_viewer import LogViewerWindow

    app = QApplication.instance() or QApplication([])
    viewer = LogViewerWindow()
    path = tmp_path / "记录.log"
    line = "2026-02-10 12:34:56.000 | INFO | main | 中文\r\n".encode()
    path.write_bytes(line + line[:-3])
    viewer._load_file(str(path))
    viewer.show()
    app.processEvents()
    assert viewer.refresh_timer.isActive()
    assert len(viewer.log_entries) == 1
    viewer.close()
    assert not viewer.refresh_timer.isActive()
    with path.open("ab") as f:
        f.write(line[-3:])
    viewer.show()
    viewer._auto_refresh()
    assert viewer.refresh_timer.isActive()
    assert viewer.log_display.toPlainText().count("中文") == 2
    viewer.level_combo.setCurrentIndex(viewer.LOG_LEVELS.index("ERROR") + 1)
    assert not viewer.filtered_entries
    path.write_bytes(line.replace(b"INFO", b"ERROR"))
    viewer._auto_refresh()
    assert len(viewer.log_entries) == len(viewer.filtered_entries) == 1
    replacement = tmp_path / "new.log"
    replacement.write_bytes(line * 3)
    replacement.replace(path)
    viewer._auto_refresh()
    assert len(viewer.log_entries) == 3 and not viewer.filtered_entries
    viewer.close()


def test_read_only_installation(session, tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths

    user = tmp_path / "用户" / "IVWNext"

    def denied(**kwargs):
        raise PermissionError

    monkeypatch.setattr(paths, "NamedTemporaryFile", denied)
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(user))
    assert paths.data_path("setting.json") == user / "setting.json"
    assert paths.data_path("preset") == user / "preset"
    assert log_client.start_session().parent == user / "logs"
    assert not (tmp_path / "logs").exists()
    assert not update_check.can_install(tmp_path)


def test_unicode_image_paths(tmp_path):
    folder = tmp_path / "我的项目.v2"
    folder.mkdir()
    path = folder / "图像.样本.png"
    pixels = np.arange(180, dtype=np.uint8).reshape(10, 6, 3)
    image_io.write_image(path, pixels)
    assert np.array_equal(image_io.read_image(path), pixels)
    assert image_io.read_image(folder / "不存在.png") is None


@pytest.mark.parametrize("machine,allowed", [("AMD64", True), ("ARM64", False), ("x86", False)])
def test_update_architecture(tmp_path, monkeypatch, machine, allowed):
    from types import SimpleNamespace

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(update_check, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(update_check.platform, "machine", lambda: machine)
    assert update_check.can_install(Path.cwd()) is allowed


def test_error_dialog_shows_both_task_types(session):
    from GUI.error_report import ErrorReportDialog

    app = QApplication.instance() or QApplication([])
    log_client.start_session()
    log_client.get_logger("ProcessUnit:ProcessUnit:输入.mp4").success("嵌入完成")
    log_client.get_logger("ExtractUnit:ExtractUnit:输入.mp4").error("提取失败")
    log_client.get_logger("ExtractUnit:ExtractUnit:其他输入.mp4").info("另一条")
    dialog = ErrorReportDialog()
    app.processEvents()
    assert dialog.textBrowser_3.toPlainText().count("嵌入完成") == 1
    assert dialog.textBrowser_4.toPlainText().count("提取失败") == 1
    dialog.comboBox_5.setCurrentIndex(1)
    assert "另一条" not in dialog.textBrowser_4.toPlainText()
    dialog.comboBox_6.setCurrentIndex(1)
    assert not dialog.textBrowser_4.toPlainText()
    dialog.close()
