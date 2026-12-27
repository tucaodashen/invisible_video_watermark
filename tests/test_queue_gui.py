import os
import sys
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from modules import ProcessUnit as pu
from GUI.instance import Instance
from MainEntrance import image_arguments


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def test_state_machine_and_queued_cancel(tmp_path, monkeypatch):
    first = pu.ProcessUnit("one", image=True)
    second = pu.ProcessUnit("two", image=True)
    started, release = threading.Event(), threading.Event()

    def job():
        started.set()
        release.wait(timeout=5)
        first.checkpoint()

    monkeypatch.setattr(first, "_execute", job)
    monkeypatch.setattr(second, "_execute", Mock())
    with ThreadPoolExecutor(1) as pool:
        assert first.enqueue() and second.enqueue()
        a, b = pool.submit(first.run), pool.submit(second.run)
        assert started.wait(5)
        first.suspend()
        assert first.paused and not first.enqueue()
        first.resume()
        assert first.running and not first.paused
        first.suspend()
        second.stop()
        first.stop()
        release.set()
        assert not a.result(timeout=5) and not b.result(timeout=5)
        assert first.stopped and second.stopped
        second._execute.assert_not_called()


def test_instance_delivery(app, tmp_path):
    file = tmp_path / "image.JPG"
    file.touch()
    other = tmp_path / "test.avif"
    other.touch()
    paths = image_arguments([str(file), str(file), "bad.mov", str(other)])
    assert paths == [str(file.resolve()), str(other.resolve())]
    events = []
    name = "ivw-test-" + uuid.uuid4().hex
    primary = Instance(events.append, name)
    assert primary.start(paths)
    assert events == [paths]
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            """
import sys
from PySide6.QtCore import QCoreApplication
from GUI.instance import Instance
app = QCoreApplication(sys.argv)
app.setApplicationName(sys.argv[2])
assert not Instance(None, sys.argv[1]).start(sys.argv[3:])
""",
            name,
            app.applicationName(),
            *paths,
        ]
    )
    deadline = time.monotonic() + 20
    while child.poll() is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    primary.server.close()
    primary.lock.unlock()
    assert child.wait(timeout=2) == 0 and events == [paths, paths]


def test_splash_remains_responsive_during_load(app, monkeypatch):
    from GUI import Startup_Splash as startup
    from PySide6.QtCore import QTimer

    waiting = threading.Event()
    release = threading.Event()
    ticks = []
    opened = []

    def slow_load(worker):
        worker.status.emit("loading")
        waiting.set()
        if not release.wait(5):
            raise TimeoutError("GUI did not respond")

    def build(splash):
        opened.append(threading.get_ident())
        splash.close()
        return iter(())

    monkeypatch.setattr(startup.StartupLoader, "load", slow_load)
    monkeypatch.setattr(startup.SplashScreen, "_build_workspace", build)
    splash = startup.SplashScreen()
    splash.show()

    def tick():
        if waiting.is_set() and splash.Tips.text() == "loading":
            ticks.append(splash.isVisible())
            if len(ticks) == 3:
                splash.accept_images(["pending.png"])
                release.set()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(10)
    try:
        deadline = time.monotonic() + 6
        while not opened and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.002)
        assert ticks[:3] == [True] * 3
        assert splash.pending_images == ["pending.png"]
        assert opened == [threading.get_ident()]
    finally:
        timer.stop()
        release.set()
        splash.loader.wait()
        splash.close()


def test_splash_reports_loader_error(app, monkeypatch):
    from GUI import Startup_Splash as startup

    def fail(worker):
        raise OSError("cannot load")

    errors = []
    monkeypatch.setattr(startup.StartupLoader, "load", fail)
    monkeypatch.setattr(startup.SplashScreen, "_fail", lambda self, detail: errors.append(detail))
    splash = startup.SplashScreen()
    splash.show()
    try:
        deadline = time.monotonic() + 5
        while not errors and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.002)
        assert len(errors) == 1 and "cannot load" in errors[0]
        assert not hasattr(splash, "MainWindow")
    finally:
        splash.loader.wait()
        splash.close()


def test_gui_smoke(app, tmp_path, monkeypatch):
    import shutil
    from GUI import Startup_Splash
    from tests.test_media_pipeline import make_video
    from BasicSystem import const
    from modules import metadata
    from PIL import Image

    monkeypatch.chdir(tmp_path)
    shutil.copytree(Path(__file__).resolve().parents[1] / "assets", "assets")
    video = make_video(tmp_path / "foo.01.mp4")
    image = tmp_path / "image.PNG"
    Image.new("RGB", (300, 300)).save(image)
    sentinel = Path("WorkPath/user")
    sentinel.parent.mkdir()
    sentinel.touch()
    failures = []
    monkeypatch.setattr(Startup_Splash.SplashScreen, "_fail", lambda self, detail: failures.append(detail))
    splash = Startup_Splash.SplashScreen()
    splash.show()
    splash.accept_images([str(image)])
    deadline = time.monotonic() + 30
    while not failures and not hasattr(splash, "MainWindow") and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert splash.loader.wait(5000)
    assert not failures, failures
    assert not splash.isVisible()
    main = splash.MainWindow
    main.freq_detail.stop()
    main.check_update_timer.stop()
    try:
        assert sentinel.exists()
        win = main.image_process
        from modules import update_check

        monkeypatch.setattr(update_check, "latest", Mock(side_effect=TimeoutError("offline")))
        buttons = []
        messages = []
        main.update_button_signal.connect(buttons.append)
        main.thumbnail_status_signal.connect(messages.append)
        main._check_update_from_github()
        assert buttons == [False, True] and "offline" in messages[-1]
        assert main.check_thread is None
        win.radioButton_3.setChecked(True)
        for value in ("abc", "xyz"):
            win.lineEdit.setText(value)
            win.generate_profile()
            assert win.content == value

        main.create_single_task([str(video)])
        form = main.setUp_form
        assert form.SB_Slicelength.value() >= 1
        form.CB_WatermarkAgori.setCurrentIndex(1)
        form.CB_WatermarkAgori.setCurrentIndex(2)
        assert not form.CB_IW.isChecked()
        form.LE_WatermarkContent.setText("TEST")
        form.LE_VideoExportPath.setText(str(tmp_path / "results"))
        form.CB_Sampler.setCurrentIndex(3)
        assert form.check_validity()
        config = form.save_watermark_profile()
        assert config["watermark_method"] == const.WatermarkAlgorithm.TEXT_FREQM
        from GUI.main import Preset_Confirm

        metadata.save_preset(Path("preset/demo.json"), config)
        confirm = Preset_Confirm("demo", [str(video)], main)
        batch = []
        confirm.LE_WC.setText("TEXT")
        confirm.LE_OP.setText("batch")
        confirm.save_batch.connect(batch.append)
        confirm.generate_template()
        assert batch[0][1] == [str(video)]
        main.set_batch_file(batch[0])
        assert main.task_queue[0].output_path == str(Path("batch") / "foo.01")
        main.save_profile(config)
        main.save_profile(config)
        main.delete_selected_task(1)
        main.save_profile(config)
        assert [t.index for t in main.task_queue] == [1, 3, 4]
        first, second, third = main.task_queue
        first.enqueue()
        first.suspend()
        second.enqueue()
        second.suspend()
        main.launch_selected_task(1)
        assert first.paused and second.running
        main.queue_stop()
        assert first.stopped and second.stopped
        worker = Mock(return_value=True)
        monkeypatch.setattr(third, "run", worker)
        seen = []
        monkeypatch.setattr(main, "set_status", lambda: seen.append(threading.current_thread()))
        main.start_all_task()
        main.task_pool.shutdown(wait=True)
        worker.assert_called_once()
        assert seen == [threading.main_thread()]
        main.show_recover_window()
        main.set_batch_file([config, [str(video), str(video)]])
        assert main.task_queue[-1].output_path.endswith("foo.01-2")
        main.recover_window.set_progress(0.5)
        assert main.recover_window.progressBar.value() == 50
    finally:
        win.close()
        external = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            main.close()
            splash.close()
            assert external.poll() is None
        finally:
            if external.poll() is None:
                external.terminate()
            external.wait(timeout=5)


def test_failed_download_never_installs(app, monkeypatch):
    from GUI.main import check_update

    window = check_update("v1.0.0", "example", ("https://example.invalid", "sha256:" + "0" * 64))
    installer = Mock()
    monkeypatch.setattr(window, "install", installer)
    window.downloaded(False, "error.zip", "offline")
    installer.assert_not_called()
    assert "offline" in window.textBrowser.toPlainText()
    window.close()


def test_encoder_workspace(app, tmp_path, monkeypatch):
    import shutil
    from GUI.main import MainWindow
    from tests.test_media_pipeline import make_video
    from modules import metadata, GenerateVideo

    monkeypatch.chdir(tmp_path)
    shutil.copytree(Path(__file__).resolve().parents[1] / "assets", "assets")
    folder = tmp_path / "素材"
    folder.mkdir()
    source = make_video(folder / "clip.mp4", n=6, audio=1)
    monkeypatch.setenv("PATH", "")
    main = MainWindow()
    main.check_update_timer.stop()
    main.freq_detail.stop()
    main.show()
    try:
        main.resize(900, 590)
        main.visit(folder)
        app.processEvents()
        assert main.left.count() == main.right.count() == main.split.count() == 2
        assert main.QueueList.empty.isVisible() and not main.StartButton.isEnabled()
        main.browser.setCurrentItem(main.browser.topLevelItem(0))
        assert (
            main.browser.mimeData(main.browser.selectedItems()).urls()[0].toLocalFile()
            == source.as_posix()
        )
        main.filterText.setText("mov")
        assert main.builtins.child(0).isHidden()
        main.PresentList.setCurrentItem(main.builtins.child(1))
        assert main.applyBtn.isEnabled() and not main.DeletePresentButton.isEnabled()
        main.applyBtn.click()
        form = main.setUp_form
        assert form.CB_VideoExportFormat.currentText() == "MOV"
        assert form.LE_BitRate.text() == "12M"
        form.CB_MultiProcess.setChecked(False)
        form.LE_WatermarkContent.setText("TEST")
        form.LE_wmpara1.setText("4321")
        form.LE_wmpara2.setText("1234")
        form.LE_VideoExportPath.setText(str(tmp_path / "out"))
        form.CB_Sampler.setCurrentIndex(3)
        assert form.check_validity()
        form.PB_Confirm.click()
        assert main.QueueList.rowCount() == 1 and main.StartButton.isEnabled()
        assert main.QueueList.item(0, 2).text() == "MOV"
        assert not main.QueueList.empty.isVisible()
        unit = main.task_queue[0]
        from PySide6.QtWidgets import QMenu

        main.show_context_menu(main.QueueList.visualItemRect(main.QueueList.item(0, 1)).center())
        menu = app.activePopupWidget()
        assert isinstance(menu, QMenu)
        assert [a.isEnabled() for a in menu.actions()] == [True, False, False, True]
        menu.close()
        new_folder = tmp_path / "final"
        monkeypatch.setattr("GUI.main.QFileDialog.getExistingDirectory", lambda *a: str(new_folder))
        main.QueueList.cellDoubleClicked.emit(0, 5)
        assert unit.output_path == str(new_folder)
        assert str(new_folder) in main.QueueList.item(0, 5).text()
        main.StartButton.click()
        main.task_pool.shutdown(wait=True)
        assert unit.completed, unit.failure
        app.processEvents()
        main.update_total_progress()
        main.update_details()
        assert not unit.last_preview.isNull()
        assert main.taskBar.value() == main.QueueProgressBar.value() == 100
        assert len(GenerateVideo.streams(GenerateVideo.probe(unit.saved_files[0]), "audio")) == 1
        main.removeTask.click()
        assert not main.task_queue and main.QueueList.empty.isVisible()
        main.filterText.clear()
        main.CreatePresentButton.click()
        preset = main.setUp_form
        preset.CB_WatermarkAgori.setCurrentIndex(2)
        preset.LE_PresetName.setText("demo")
        assert preset.LE_WatermarkContent.isHidden() and preset.LE_VideoExportPath.isHidden()
        preset.PB_saveaspreset.click()
        assert not preset.isVisible()
        assert main.users.child(0).text(0) == "demo"
        assert metadata.read(Path("preset/demo.json"))["watermark_content"] is None
    finally:
        main.close()


def test_dialog_cleanup_lazy_queue_and_sorted_images(app, tmp_path, monkeypatch):
    import shutil
    import av
    from PySide6.QtCore import QEvent, Qt
    from GUI import ImageViewer
    from GUI.main import MainWindow, CreateNewProject
    from tests.test_media_pipeline import make_video, task
    from PIL import Image

    monkeypatch.chdir(tmp_path)
    shutil.copytree(Path(__file__).resolve().parents[1] / "assets", "assets")
    src = make_video(tmp_path / "one.mp4", n=2)
    second = tmp_path / "two.mp4"
    shutil.copyfile(src, second)
    opened = Mock(wraps=av.open)
    monkeypatch.setattr(av, "open", opened)
    main = MainWindow()
    main.check_update_timer.stop()
    try:
        for _ in range(4):
            main.create_single_task([str(src)])
            main.setUp_form.close()
            app.sendPostedEvents(None, QEvent.DeferredDelete)
        assert not main.findChildren(CreateNewProject)
        assert opened.call_count == 1
        for i, video in enumerate((src, second), 1):
            job = task(video, tmp_path / str(i))
            job.index = i
            main.task_queue.append(job)
        main.sync_queue()
        assert opened.call_count == 2
        item = main.QueueList.item(0, 1)
        main.sync_queue()
        assert main.QueueList.item(0, 1) is item
        main.delete_selected_task(0)
        assert main.row_by_key[job.progress_identify] == 0
        paths = [str(tmp_path / f"{i}.png") for i in range(4)]
        for path in paths:
            Image.new("RGB", (20, 20)).save(path)
        img = ImageViewer.ImageProcessWindow([], main)
        resize = Mock(wraps=img.adjust_column_widths)
        monkeypatch.setattr(img, "adjust_column_widths", resize)
        monkeypatch.setattr(ImageViewer, "display_image_file_select_window", lambda: paths)
        img.select_new()
        resize.assert_called_once()
        img.FileList.sortItems(0, Qt.DescendingOrder)
        img.switch_correct_image(paths[1])
        assert img.FileList.item(img.FileList.currentRow(), 1).text() == paths[1]
        img.delete_select()
        assert paths[1] not in img.files
        img.close()
    finally:
        main.close()
