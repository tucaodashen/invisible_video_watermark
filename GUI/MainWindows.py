"""Responsive Qt workspace. Keep presentation separate from the task controller."""

from gettext import gettext as _
from pathlib import Path

from PySide6.QtCore import QMimeData, QSize, QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import isDarkTheme

ICONS = {
    "minus": "M4 12h16",
    "home": "M2 11L12 3L22 11M5 9V21H10V14H14V21H19V9",
    "up": "M5 11l7-7 7 7M12 4V21",
    "output": "M13 6H5Q3 6 3 8V19Q3 21 5 21H16Q18 21 18 19V12M11 13L21 3M15 3H21V9",
    "refresh": "M4 11a8 8 0 1 1 2 6M4 5v6h6",
    "film": "M2 4H22V20H2ZM6 4V20M18 4V20M2 9H6M2 15H6M18 9H22M18 15H22",
    "picture": "M3 4H21V20H3ZM4 16L9 11L14 16L17 13L21 17M16 9h.5",
    "preset": "M6 2H14L19 7V22H6ZM14 2V8H19M9 12H16M9 16H14",
    "search": "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5 M7 10.5h7M10.5 7v7",
    "options": "M3 6h4m4 0h10M3 12h11m4 0h3M3 18h4m4 0h10M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M11 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
    "plus": "M4 12h16M12 4v16",
    "folder": "M4 5H9L12 8H20Q22 8 22 10V18Q22 20 20 20H4Q2 20 2 18V7Q2 5 4 5Z",
    "play": "M6 4L20 12 6 20Z",
    "pause": "M8 5V19M16 5V19",
    "stop": "M5 5h14v14H5z",
    "trash": "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7",
}


def icon(name, color, size=18):
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    fill = color if name in ("play", "stop") else "none"
    with QPainter(pix) as painter:
        QSvgRenderer(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{ICONS[name]}" stroke="{color}" stroke-width="1.85" fill="{fill}" stroke-linecap="round" stroke-linejoin="round"/></svg>'.encode()
        ).render(painter)
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def text(value, name, align=None):
    label = QLabel(value)
    label.setTextFormat(Qt.PlainText)
    label.setObjectName(name)
    if align:
        label.setAlignment(align)
    return label


def box(layout_type, parent=None, margin=0, gap=0):
    layout = layout_type(parent)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(gap)
    return layout


class MediaList(QTreeWidget):
    """Expose file URLs to the queue and to other desktop applications."""

    def mimeData(self, items):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(i.data(0, Qt.UserRole)) for i in items])
        return data


class QueueTable(QTableWidget):
    received = Signal(list)

    def __init__(self):
        super().__init__(0, 6)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.empty = QLabel(_("将媒体拖到此处，或点击 + 添加文件"), self.viewport())
        self.empty.setObjectName("empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setAttribute(Qt.WA_TransparentForMouseEvents)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.empty.setGeometry(self.viewport().rect())

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setProperty("dropping", True)
            self.style().polish(self)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.setProperty("dropping", False)
        self.style().polish(self)

    def dropEvent(self, event):
        self.dragLeaveEvent(event)
        event.setDropAction(Qt.CopyAction)
        event.accept()
        self.received.emit([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])


class FitLabel(QLabel):
    """A small display that never increases the minimum size of a splitter."""

    def __init__(self, name=""):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setValue("—")

    def setValue(self, value):
        self.value = value
        self.setToolTip(value)
        self.fit()

    def fit(self):
        self.setText(self.fontMetrics().elidedText(self.value, Qt.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class Viewer(QLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName("viewer")
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.original = None
        self.setText(_("输出预览"))

    def display(self, pix):
        if pix is not self.original:
            self.original = pix
            self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        if self.original is None:
            self.setText(_("输出预览"))
        else:
            self.setPixmap(
                self.original.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )


def tool(name, tip, slot=None, title=""):
    btn = QToolButton()
    btn.symbol = name
    btn.setToolTip(tip)
    btn.setAccessibleName(tip)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setIconSize(QSize(17, 17))
    if title:
        btn.setText(title)
        btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    if slot:
        btn.clicked.connect(slot)
    return btn


def panel(parent, title):
    frame = QFrame()
    frame.setObjectName("panel")
    parent.addWidget(frame)
    frame.setMinimumSize(200, 155)
    col = box(QVBoxLayout, frame, 1)
    head = QFrame()
    head.setObjectName("head")
    row = box(QHBoxLayout, head, 0, 8)
    row.setContentsMargins(11, 0, 9, 0)
    head.setFixedHeight(34)
    row.addWidget(text(title, "tab"))
    col.addWidget(head)
    return col, row


def bar(col):
    row = box(QHBoxLayout, gap=3)
    row.setContentsMargins(7, 4, 7, 4)
    col.addLayout(row)
    return row


def meter():
    widget = QProgressBar()
    widget.setValue(0)
    widget.setTextVisible(False)
    widget.setFixedHeight(5)
    return widget


VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".avi"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".avif"}
# Output profiles only. The user always chooses the watermark and destination.
PROFILES = (
    ("H.264  ·  MP4", "MP4", "6M", "10M"),
    ("H.264  ·  MOV", "MOV", "12M", "20M"),
    ("H.264  ·  MKV", "MKV", "8M", "14M"),
)


class Ui_MainWindow:
    def setupUi(self, window):
        window.setWindowTitle(_("IVW  ·  隐形水印编码器"))
        window.setMinimumSize(860, 570)
        window.resize(1280, 800)
        self.make_menu()
        root = QWidget()
        root.setObjectName("workspace")
        window.setCentralWidget(root)
        col = box(QVBoxLayout, root, 4)
        self.split = QSplitter(Qt.Horizontal)
        col.addWidget(self.split, 1)
        self.left = QSplitter(Qt.Vertical)
        self.right = QSplitter(Qt.Vertical)
        self.split.addWidget(self.left)
        self.split.addWidget(self.right)
        self.build_media()
        self.build_presets()
        self.build_queue()
        self.build_monitor()
        for splitter in (self.split, self.left, self.right):
            splitter.setChildrenCollapsible(False)
            splitter.setHandleWidth(5)
        self.split.setStretchFactor(1, 1)
        self.reset_workspace()
        self.apply_colors()
        path = Path(QStandardPaths.writableLocation(QStandardPaths.MoviesLocation))
        self.visit(path if path.is_dir() else Path.home())

    def reset_workspace(self):
        self.split.setSizes([330, 930])
        self.left.setSizes([415, 345])
        self.right.setSizes([456, 304])

    def make_menu(self):
        shortcuts = [
            (
                _("文件"),
                [
                    (_("添加文件…"), "Ctrl+O", self.browse_files),
                    (_("导入文件夹…"), "Ctrl+Shift+O", self.select_folder),
                    (_("新建预设…"), "Ctrl+N", self.create_new_preset),
                    (_("退出"), "Ctrl+Q", self.close),
                ],
            ),
            (
                _("队列"),
                [
                    (_("启动或继续队列"), "Ctrl+Return", self.start_all_task),
                    (_("暂停队列"), "", self.queue_suspend),
                    (_("停止队列"), "", self.queue_stop),
                    (_("移除选中任务"), "", self.remove_selected),
                ],
            ),
            (
                _("工具"),
                [
                    (_("提取水印…"), "Ctrl+R", self.show_recover_window),
                    (_("图片放大…"), "", self.display_upscale_window),
                    (_("偏好设置…"), "Ctrl+,", self.display_preference),
                ],
            ),
            (
                _("窗口"),
                [
                    (_("重置工作区布局"), "", self.reset_workspace),
                    (_("查看日志"), "", self.preference_window.display_log_window),
                ],
            ),
            (
                _("帮助"),
                [
                    (_("问题反馈"), "", self.show_error_feedback),
                    (
                        _("开源许可"),
                        "",
                        lambda: self.jump_to_website("https://opensource.org/license/mit"),
                    ),
                    (_("关于"), "", self.display_credit),
                ],
            ),
        ]
        for title, items in shortcuts:
            menu = self.menuBar().addMenu(title)
            for label, key, slot in items:
                action = menu.addAction(label)
                action.triggered.connect(slot)
                if key:
                    action.setShortcut(key)

    def build_media(self):
        col, header = panel(self.left, _("媒体浏览器"))
        header.addStretch()
        header.addWidget(tool("refresh", _("刷新"), lambda: self.visit(self.directory)))
        row = bar(col)
        row.addWidget(tool("home", _("主目录"), lambda: self.visit(Path.home())))
        row.addWidget(tool("up", _("上一级"), lambda: self.visit(self.directory.parent)))
        self.address = QLineEdit()
        self.address.setPlaceholderText(_("输入文件夹路径"))
        self.address.returnPressed.connect(lambda: self.visit(Path(self.address.text()).expanduser()))
        row.addWidget(self.address, 1)
        row.addWidget(tool("folder", _("浏览文件夹"), self.choose_directory))
        tree = self.browser = MediaList()
        tree.setColumnCount(2)
        tree.setHeaderLabels([_("名称"), _("类型")])
        tree.setRootIsDecorated(False)
        tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        tree.setDragEnabled(True)
        tree.setUniformRowHeights(True)
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        tree.setColumnWidth(1, 70)
        tree.itemDoubleClicked.connect(self.open_media)
        col.addWidget(tree, 1)
        actions = bar(col)
        self.mediaCount = text("", "muted")
        actions.addWidget(self.mediaCount, 1)
        self.addSelection = tool("plus", _("导入选中的媒体"), self.import_selected, _("添加到队列"))
        self.addSelection.setEnabled(False)
        tree.itemSelectionChanged.connect(
            lambda: self.addSelection.setEnabled(bool(tree.selectedItems()))
        )
        actions.addWidget(self.addSelection)

    def choose_directory(self):
        path = QFileDialog.getExistingDirectory(self, _("浏览文件夹"), str(self.directory))
        if path:
            self.visit(Path(path))

    def visit(self, path):
        try:
            path = path.resolve()
            items = sorted(
                (
                    p
                    for p in path.iterdir()
                    if not p.name.startswith(".")
                    and (p.is_dir() or p.suffix.lower() in VIDEO_TYPES | IMAGE_TYPES)
                ),
                key=lambda p: (not p.is_dir(), p.name.casefold()),
            )
        except (OSError, RuntimeError):
            self.address.setText(str(getattr(self, "directory", "")))
            self.update_status_message(_("无法打开该目录"))
            return
        self.directory = path
        self.address.setText(str(path))
        self.address.setToolTip(str(path))
        self.browser.clear()
        for item in items:
            folder = item.is_dir()
            ext = item.suffix.lower()
            kind = "folder" if folder else ("film" if ext in VIDEO_TYPES else "picture")
            row = QTreeWidgetItem([item.name, _("文件夹") if folder else ext[1:].upper()])
            row.setData(0, Qt.UserRole, str(item))
            row.setToolTip(0, item.name)
            row.setIcon(0, self.file_icons[kind])
            self.browser.addTopLevelItem(row)
        self.mediaCount.setText(_("{} 项").format(len(items)))

    def open_media(self, item, column):
        path = Path(item.data(0, Qt.UserRole))
        if path.is_dir():
            self.visit(path)
        else:
            self.import_paths([str(path)])

    def selected_files(self):
        return [row.data(0, Qt.UserRole) for row in self.browser.selectedItems()]

    def import_selected(self):
        self.import_paths(self.selected_files())

    def build_presets(self):
        col, header = panel(self.left, _("预设浏览器"))
        header.addStretch()
        self.CreatePresentButton = tool("plus", _("新建预设"))
        self.DeletePresentButton = tool("trash", _("删除自定义预设"))
        header.addWidget(self.CreatePresentButton)
        header.addWidget(self.DeletePresentButton)
        row = bar(col)
        self.filterText = QLineEdit()
        self.filterText.setPlaceholderText(_("搜索预设"))
        self.filterText.setClearButtonEnabled(True)
        self.filterText.textChanged.connect(self.filter_presets)
        row.addWidget(self.filterText)
        tree = self.PresentList = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setIndentation(17)
        self.users = QTreeWidgetItem(tree, [_("用户预设")])
        self.builtins = QTreeWidgetItem(tree, [_("输出预设")])
        for index, profile in enumerate(PROFILES):
            item = QTreeWidgetItem(self.builtins, [profile[0] + "   " + profile[2] + "bps"])
            item.setData(0, Qt.UserRole, index)
        tree.expandAll()
        tree.itemDoubleClicked.connect(self.browse_for_preset)
        col.addWidget(tree, 1)
        self.applyBtn = tool("plus", _("使用所选预设导入视频"), self.browse_for_preset, _("应用预设"))
        row = bar(col)
        self.presetCount = text("", "muted")
        row.addWidget(self.presetCount, 1)
        row.addWidget(self.applyBtn)
        tree.itemSelectionChanged.connect(self.preset_selection)
        self.preset_selection()

    def filter_presets(self):
        query = self.filterText.text().casefold()
        for group in (self.users, self.builtins):
            for i in range(group.childCount()):
                child = group.child(i)
                child.setHidden(query not in child.text(0).casefold())
            if query:
                group.setExpanded(True)
        self.preset_selection()

    def preset_selection(self):
        item = self.PresentList.currentItem()
        valid = item is not None and item.parent() is not None and not item.isHidden()
        self.DeletePresentButton.setEnabled(valid and item.parent() is self.users)
        self.applyBtn.setEnabled(valid)

    def build_queue(self):
        col, header = panel(self.right, _("队列"))
        self.queueCount = text("0", "muted")
        header.addWidget(self.queueCount)
        header.addStretch()
        header.addWidget(tool("options", _("偏好设置"), self.display_preference))
        row = bar(col)
        self.pickFiles = tool("plus", _("添加文件 (Ctrl+O)"), self.browse_files)
        self.pickFolder = tool("folder", _("导入文件夹"), self.select_folder)
        self.removeTask = tool("minus", _("移除选中任务"), self.remove_selected)
        self.openOutput = tool("output", _("打开输出目录"), self.open_selected_output)
        for b in (self.pickFiles, self.pickFolder, self.removeTask, self.openOutput):
            row.addWidget(b)
        self.removeTask.setEnabled(False)
        self.openOutput.setEnabled(False)
        row.addSpacing(9)
        row.addWidget(tool("search", _("提取水印 (Ctrl+R)"), self.show_recover_window, _("提取水印")))
        row.addStretch()
        self.PauseButton = tool("pause", _("暂停队列"))
        self.StopButton = tool("stop", _("停止队列"))
        self.StartButton = tool("play", _("启动或继续队列 (Ctrl+Enter)"))
        for b in (self.PauseButton, self.StopButton, self.StartButton):
            b.setEnabled(False)
            row.addWidget(b)
        table = self.QueueList = QueueTable()
        table.setHorizontalHeaderLabels(
            ["ID", _("源文件"), _("格式"), _("水印算法"), _("状态"), _("输出文件")]
        )
        table.hideColumn(0)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(41)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.ElideMiddle)
        table.received.connect(self.import_paths)
        head = table.horizontalHeader()
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.moveSection(5, 4)
        for i, width in [(2, 78), (3, 110), (4, 104)]:
            table.setColumnWidth(i, width)
        for i in (1, 5):
            head.setSectionResizeMode(i, QHeaderView.Stretch)
        col.addWidget(table, 1)
        foot = bar(col)
        foot.addWidget(text(_("队列进度"), "muted"))
        foot.addSpacing(8)
        self.QueueProgressBar = meter()
        foot.addWidget(self.QueueProgressBar, 1)
        self.L_TotalProgress = text("0%", "muted")
        self.QueueProgressBar.valueChanged.connect(lambda n: self.L_TotalProgress.setText(f"{n}%"))
        foot.addSpacing(6)
        foot.addWidget(self.L_TotalProgress)

    def build_monitor(self):
        col, header = panel(self.right, _("编码"))
        header.addStretch()
        self.stateLabel = text(_("空闲"), "muted")
        header.addWidget(self.stateLabel)
        body = box(QHBoxLayout, gap=20)
        body.setContentsMargins(15, 12, 15, 8)
        self.preview = Viewer()
        body.addWidget(self.preview, 4)
        self.values = []
        self.info = QGridLayout()
        self.info.setColumnStretch(1, 1)
        self.info.setHorizontalSpacing(15)
        self.info.setVerticalSpacing(2)
        for n, title in enumerate([_("源文件"), _("输出"), _("视频"), _("音频"), _("已用时间")]):
            self.info.addWidget(text(title, "muted"), n, 0)
            value = FitLabel()
            self.values.append(value)
            self.info.addWidget(value, n, 1)
        body.addLayout(self.info, 6)
        col.addLayout(body, 1)
        foot = bar(col)
        foot.addWidget(text(_("任务进度"), "muted"))
        foot.addSpacing(8)
        self.taskBar = meter()
        foot.addWidget(self.taskBar, 1)
        self.taskPercent = text("0%", "muted")
        foot.addSpacing(6)
        foot.addWidget(self.taskPercent)
        self.taskBar.valueChanged.connect(lambda n: self.taskPercent.setText(f"{n}%"))

    def apply_colors(self):
        dark = isDarkTheme()
        base, panel, ink, sub, line, field, accent, hover, selected = (
            (
                "#181818",
                "#272727",
                "#dddddd",
                "#a5a5a5",
                "#414141",
                "#1e1e1e",
                "#68afff",
                "#373737",
                "#394858",
            )
            if dark
            else (
                "#bbbdbf",
                "#f5f5f5",
                "#262626",
                "#606060",
                "#d5d5d5",
                "#ffffff",
                "#1e63a7",
                "#e5e5e5",
                "#c9e1f6",
            )
        )
        self.output_color = QColor(accent)
        for row in range(self.QueueList.rowCount()):
            self.QueueList.item(row, 5).setForeground(self.output_color)
        self.menuBar().setStyleSheet(
            f"QMenuBar {{background:{panel};color:{ink};padding:2px;font-size:13px}} QMenuBar::item {{padding:4px 10px}} QMenuBar::item:selected {{background:{hover}}}"
        )
        self.centralWidget().setStyleSheet(f"""
        #workspace {{background:{base};}}
        #workspace QSplitter::handle {{background:{base}}}
        #workspace QSplitter::handle:hover {{background:{accent}}}
        #workspace #panel {{background:{panel};border:0;border-radius:0}}
        #workspace #head {{background:{panel};border:0;border-bottom:1px solid {line};border-radius:0}}
        #workspace QLabel {{background:transparent;color:{ink};border:0;font-size:13px}}
        #workspace QLabel#muted {{color:{sub};font-size:12px}}
        #workspace QLabel#tab {{font-size:13px;font-weight:600;border-bottom:2px solid {ink};border-radius:0;padding:6px 0}}
        #workspace QLabel#empty {{color:{sub};font-size:14px}}
        #workspace QLabel#viewer {{background:#111;color:#888;border-radius:0}}
        #workspace QToolButton {{background:transparent;color:{ink};border:1px solid transparent;
             border-radius:2px;padding:2px 5px;min-height:20px;font-size:12px}}
        #workspace QToolButton:hover {{background:{hover};border-color:{line}}}
        #workspace QToolButton:focus {{border-color:{accent}}}
        #workspace QToolButton:pressed {{background:{selected}}}
        #workspace QToolButton:disabled {{color:{sub}}}
        #workspace QLineEdit {{color:{ink};background:{field};border:1px solid {line};border-radius:3px;padding:2px 6px;min-height:20px;font-size:12px}}
        #workspace QLineEdit:focus {{border-color:{accent}}}
        #workspace QProgressBar {{background:{line};border:0;border-radius:0}}
        #workspace QProgressBar::chunk {{background:{accent};border-radius:0}}
        #workspace QTableWidget,#workspace QTreeWidget {{background:{panel};border:0;outline:0;color:{ink};font-size:13px}}
        #workspace QTableWidget[dropping="true"] {{border:1px solid {accent};background:{selected}}}
        #workspace QHeaderView,#workspace QHeaderView::section {{background:{field};color:{sub};padding:4px 7px;border:0;border-right:1px solid {line};font-size:12px;font-weight:400}}
        #workspace QHeaderView {{padding:0;border:0}}
        #workspace QTableWidget::item {{border-bottom:1px solid {line};padding:4px 7px}}
        #workspace QTreeWidget::item {{height:27px;padding-left:3px}}
        #workspace QAbstractItemView::item:hover {{background:{hover}}}
        #workspace QAbstractItemView::item:selected {{background:{selected};color:{ink}}}
        """)
        for b in self.centralWidget().findChildren(QToolButton):
            if hasattr(b, "symbol"):
                b.setIcon(icon(b.symbol, "#72ce7b" if b.symbol == "play" else ink))
        self.file_icons = {k: icon(k, sub, 16) for k in ("folder", "film", "picture", "preset")}
        for group in (self.users, self.builtins):
            group.setIcon(0, self.file_icons["folder"])
            for n in range(group.childCount()):
                group.child(n).setIcon(0, self.file_icons["preset"])
        if hasattr(self, "directory"):
            self.visit(self.directory)
