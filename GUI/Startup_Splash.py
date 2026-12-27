from BasicSystem.paths import data_path
import gettext
import sys
import traceback
from PySide6.QtWidgets import QWidget, QApplication
from PySide6.QtWidgets import QLabel, QVBoxLayout, QProgressBar, QMessageBox
from PySide6.QtCore import QThread, QTimer, Qt, Signal, Slot

_ = gettext.gettext


class StartupLoader(QThread):
    status = Signal(str)
    failure = None

    def run(self):
        try:
            self.load()
        except Exception:
            self.failure = traceback.format_exc()

    def load(self):
        from BasicSystem.log_client import start_session

        start_session()
        data_path("preset").mkdir(exist_ok=True)
        # Warm up the slow imports without importing GUI.main here. It sets
        # the application theme and must run on the GUI thread.
        self.status.emit(_("正在加载媒体和水印组件…"))
        from modules import PyAv, watermarkdecoder, text_postprocess  # noqa: F401
        import requests  # noqa: F401

        self.status.emit(_("正在加载界面资源…"))
        import scipy.ndimage  # noqa: F401
        from GUI import allin_rc  # noqa: F401

        self.status.emit(_("正在检测渲染设备…"))
        from modules.pltform import get_render_devices

        get_render_devices()  # Cached for GUI.main.


class SplashScreen(QWidget):
    def __init__(self):
        super().__init__()
        self.pending_images = []
        self.loader = StartupLoader(self)
        self.loader.status.connect(self._status)
        self.loader.finished.connect(self._loaded)
        self.setWindowFlags(Qt.SplashScreen | Qt.FramelessWindowHint)
        self.setFixedSize(380, 135)
        self.setStyleSheet(
            "QWidget {background:#252525;color:#ddd;} QProgressBar {border:none;background:#414141;} QProgressBar::chunk {background:#639de5;}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        title = QLabel(_("IVW   /   隐形水印编码器"))
        title.setStyleSheet("font-size:18px;font-weight:600")
        layout.addWidget(title)
        self.Tips = QLabel()
        layout.addWidget(self.Tips)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setFixedHeight(3)
        layout.addWidget(bar)
        self.Tips.setText(_("正在加载工作区…"))
        QTimer.singleShot(0, self, self.loader.start)

    @Slot(str)
    def _status(self, message):
        self.Tips.setText(message)

    @Slot()
    def _loaded(self):
        if self.loader.failure:
            self._fail(self.loader.failure)
            return
        self.Tips.setText(_("正在加载工作区…"))
        self._steps = self._build_workspace()
        QTimer.singleShot(0, self, self._advance)

    def _fail(self, detail):
        dialog = QMessageBox(QMessageBox.Critical, _("启动失败"), detail.strip().splitlines()[-1], parent=self)
        dialog.setDetailedText(detail)
        dialog.exec()
        QApplication.exit(1)

    def accept_images(self, paths):
        if not paths:
            return
        if not hasattr(self, "MainWindow"):
            self.pending_images.extend(paths)
            return
        self.MainWindow.add_batch_process(paths)

    def custom_exception_hook(self, exc_type, exc_value, exc_traceback):
        formatted_traceback_lines = traceback.format_exception(exc_type, exc_value, exc_traceback)
        # 将列表中的行连接成一个完整的字符串
        full_traceback_string = "".join(formatted_traceback_lines)
        if "scroll_bar.py" in full_traceback_string:
            return
        self.MainWindow.show_NCW([str(exc_value), full_traceback_string])

    @Slot()
    def _advance(self):
        try:
            next(self._steps)
        except StopIteration:
            return
        except Exception:
            self._fail(traceback.format_exc())
            return
        QTimer.singleShot(0, self, self._advance)

    def _build_workspace(self):
        # Let Qt repaint between the steps that require the GUI thread.
        import qfluentwidgets  # noqa: F401
        yield

        from GUI.main import MainWindow
        yield

        self.MainWindow = MainWindow()
        self.MainWindow.showMaximized()
        sys.excepthook = self.custom_exception_hook
        self.close()
        self.accept_images(list(dict.fromkeys(self.pending_images)))
        self.pending_images.clear()


def start(images=()):
    from GUI.instance import Instance

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("IVWNext")
    pending = []
    instance = Instance(pending.extend)
    if not instance.start(images):
        return 0
    window = SplashScreen()
    instance.callback = window.accept_images
    window.accept_images(pending)
    window.show()
    try:
        return app.exec()
    finally:
        window.loader.wait()
        from BasicSystem.log_client import close_session
        close_session()
