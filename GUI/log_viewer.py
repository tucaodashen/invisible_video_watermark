import os
import re
from datetime import datetime
from typing import List, Optional, Set
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                              QHBoxLayout, QPlainTextEdit, QComboBox, QPushButton, 
                              QCheckBox, QFileDialog, QLabel, QGroupBox)
from PySide6.QtCore import QTimer, Qt, QRect, QSize
from PySide6.QtGui import QTextCharFormat, QColor, QFontDatabase, QTextCursor, QPainter

try:
    from qfluentwidgets import (FluentIcon, PushButton, ComboBox, CheckBox, 
                              isDarkTheme)
    QFLUENT_AVAILABLE = True
except ImportError:
    QFLUENT_AVAILABLE = False


class LogEntry:
    """日志条目类"""
    def __init__(self, timestamp: str, level: str, location: str, message: str, raw_line: str):
        self.timestamp = timestamp
        self.level = level
        self.location = location
        self.message = message
        self.raw_line = raw_line
        self.datetime = self._parse_timestamp(timestamp)
    
    def _parse_timestamp(self, timestamp: str) -> Optional[datetime]:
        """解析时间戳"""
        try:
            return datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            try:
                return datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                return None


class LineNumberArea(QWidget):
    """行号区域组件"""
    
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
    
    def sizeHint(self):
        return QSize(self.editor.line_number_area_width(), 0)
    
    def paintEvent(self, event):
        self.editor.line_number_area_paint_event(event)


class LogTextEdit(QPlainTextEdit):
    """带行号的文本编辑器"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.line_number_area = LineNumberArea(self)
        
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        
        self.update_line_number_area_width(0)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        
    def line_number_area_width(self):
        """计算行号区域宽度"""
        digits = len(str(max(1, self.blockCount())))
        return 8 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_line_number_area_width(self, new_block_count):
        """更新行号区域宽度"""
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)
    
    def update_line_number_area(self, rect, dy):
        """更新行号区域"""
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)
    
    def resizeEvent(self, event):
        """调整大小事件"""
        super().resizeEvent(event)
        
        cr = self.contentsRect()
        self.line_number_area.setGeometry(QRect(cr.left(), cr.top(), 
                                               self.line_number_area_width(), cr.height()))
    
    def line_number_area_paint_event(self, event):
        """绘制行号"""
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor(240, 240, 240) if not QFLUENT_AVAILABLE or not isDarkTheme() else QColor(60, 60, 60))
        
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                if QFLUENT_AVAILABLE and isDarkTheme():
                    painter.setPen(QColor(180, 180, 180))
                else:
                    painter.setPen(QColor(120, 120, 120))
                
                painter.drawText(0, int(top), self.line_number_area.width() - 3, 
                               self.fontMetrics().height(), Qt.AlignRight, number)
            
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            block_number += 1
    
    def clear(self):
        """清空文本"""
        super().clear()
        self.update_line_number_area_width(0)


class LogViewerWindow(QMainWindow):
    """日志查看器主窗口"""
    
    LOG_LEVELS = ['SUCCESS', 'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
    LOG_COLORS = {
        'SUCCESS': QColor(144, 238, 144),  # 浅绿色
        'DEBUG': QColor(211, 211, 211),    # 浅灰色
        'INFO': QColor(173, 216, 230),     # 浅蓝色
        'WARNING': QColor(255, 228, 181),  # 浅橙色
        'ERROR': QColor(255, 182, 193),    # 浅红色
        'CRITICAL': QColor(221, 160, 221)  # 浅紫色
    }
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_file_path = None
        self.log_entries: List[LogEntry] = []
        self.filtered_entries: List[LogEntry] = []
        self.selected_levels: Set[str] = set(self.LOG_LEVELS)
        self.auto_scroll = True
        self._offset = 0
        self._identity = None
        self._init_ui()
        self._setup_timer()
        
    def _init_ui(self):
        """初始化用户界面"""
        self.setWindowTitle("日志查看器")
        self.setGeometry(100, 100, 1200, 800)
        
        # 创建中央窗口
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 创建主布局
        main_layout = QVBoxLayout(central_widget)
        
        # 创建控制面板
        control_panel = self._create_control_panel()
        main_layout.addWidget(control_panel)
        
        # 创建日志显示区域（带行号）
        self.log_display = LogTextEdit()
        self.log_display.setReadOnly(True)
        main_layout.addWidget(self.log_display)
        
        # 创建状态栏
        self.status_label = QLabel("就绪")
        self.statusBar().addWidget(self.status_label)
    
    def _create_control_panel(self) -> QGroupBox:
        """创建控制面板"""
        group_box = QGroupBox("控制面板")
        layout = QHBoxLayout(group_box)
        
        # 文件选择按钮
        if QFLUENT_AVAILABLE:
            self.file_button = PushButton(FluentIcon.FOLDER, "选择日志文件")
            self.refresh_button = PushButton(FluentIcon.SYNC, "刷新")
            self.clear_button = PushButton(FluentIcon.DELETE, "清空显示")
        else:
            self.file_button = QPushButton("选择日志文件")
            self.refresh_button = QPushButton("刷新")
            self.clear_button = QPushButton("清空显示")
        
        self.file_button.clicked.connect(self._select_file)
        layout.addWidget(self.file_button)
        
        # 刷新按钮
        self.refresh_button.clicked.connect(self._refresh_log)
        self.refresh_button.setEnabled(False)
        layout.addWidget(self.refresh_button)
        
        # 日志级别过滤
        layout.addWidget(QLabel("日志级别:"))
        if QFLUENT_AVAILABLE:
            self.level_combo = ComboBox()
        else:
            self.level_combo = QComboBox()
        self.level_combo.addItems(["全部"] + self.LOG_LEVELS)
        self.level_combo.currentTextChanged.connect(self._filter_logs)
        layout.addWidget(self.level_combo)
        
        # 自动滚动复选框
        if QFLUENT_AVAILABLE:
            self.auto_scroll_checkbox = CheckBox("自动滚动")
        else:
            self.auto_scroll_checkbox = QCheckBox("自动滚动")
        self.auto_scroll_checkbox.setChecked(True)
        self.auto_scroll_checkbox.stateChanged.connect(self._toggle_auto_scroll)
        layout.addWidget(self.auto_scroll_checkbox)
        
        # 清空按钮
        self.clear_button.clicked.connect(self._clear_display)
        layout.addWidget(self.clear_button)
        
        layout.addStretch()
        
        return group_box
    
    def _setup_timer(self):
        """设置定时器用于自动刷新"""
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._auto_refresh)
        self.refresh_timer.setInterval(500)
    
    def _select_file(self):
        """选择日志文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择日志文件", "", "日志文件 (*.log *.txt);;所有文件 (*)"
        )
        if file_path:
            self._load_file(file_path)
    
    def _load_file(self, file_path: str):
        try:
            self._read_file(file_path, reset=True)
        except OSError as exc:
            self.status_label.setText(f"加载失败: {exc}")
            return
        self.current_file_path = file_path
        self.refresh_button.setEnabled(True)
        if self.isVisible():
            self.refresh_timer.start()

    def _read_file(self, file_path, reset=False):
        # Commit only complete lines. The next poll retries a partial UTF-8 sequence.
        with open(file_path, "rb") as stream:
            stat = os.fstat(stream.fileno())
            identity = stat.st_dev, stat.st_ino
            reset = reset or identity != self._identity or stat.st_size < self._offset
            offset = 0 if reset else self._offset
            stream.seek(offset)
            data = stream.read()
        complete = data[:data.rfind(b"\n") + 1]
        if not complete and not reset:
            return
        self._identity = identity
        self._offset = offset + len(complete)
        if reset:
            self.log_entries.clear()
            self.filtered_entries.clear()
            self.log_display.clear()
        start = len(self.filtered_entries)
        for line in complete.decode("utf-8", errors="replace").splitlines():
            entry = self._parse_log_line(line.strip())
            if entry:
                self.log_entries.append(entry)
                if entry.level in self.selected_levels:
                    self.filtered_entries.append(entry)
        self._append_display(self.filtered_entries[start:])

    def _parse_log_line(self, line: str) -> Optional[LogEntry]:
        """解析日志行"""
        if not line:
            return None
            
        # 匹配日志格式: 2025-12-07 19:59:54.111 | DEBUG    | main:_get_duration_opencv | Video duration: 9.3663125 seconds
        pattern = r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?)\s*\|\s*(\w+)\s*\|\s*([^\|]+)\s*\|\s*(.*)$'
        match = re.match(pattern, line)
        
        if match:
            timestamp, level, location, message = match.groups()
            return LogEntry(timestamp, level.strip(), location.strip(), message.strip(), line)
        
        # 如果不匹配标准格式，仍然作为日志条目保存
        return LogEntry("", "UNKNOWN", "", line, line)
    
    def _filter_logs(self):
        """过滤日志"""
        selected_text = self.level_combo.currentText()
        
        if selected_text == "全部":
            self.selected_levels = set(self.LOG_LEVELS)
        else:
            self.selected_levels = {selected_text}
        
        self._apply_filter()
    
    def _apply_filter(self):
        """应用过滤器"""
        self.filtered_entries = [
            entry for entry in self.log_entries 
            if entry.level in self.selected_levels
        ]
        
        self.log_display.clear()
        self._append_display(self.filtered_entries)

    def _append_display(self, entries):
        cursor = self.log_display.textCursor()
        cursor.movePosition(QTextCursor.End)
        for entry in entries:
            # 根据日志级别设置背景颜色
            color = self.LOG_COLORS.get(entry.level, QColor(255, 255, 255))
            
            char_format = QTextCharFormat()
            char_format.setBackground(color)
            char_format.setForeground(QColor(25, 25, 25))
            
            cursor.setCharFormat(char_format)
            cursor.insertText(entry.raw_line + "\n")
        
        # 自动滚动到底部
        if self.auto_scroll:
            scrollbar = self.log_display.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())
        
        # 更新状态栏
        self.status_label.setText(f"显示 {len(self.filtered_entries)} / {len(self.log_entries)} 条记录")
    
    def _toggle_auto_scroll(self, state: int):
        """切换自动滚动"""
        self.auto_scroll = self.auto_scroll_checkbox.isChecked()
    
    def _refresh_log(self):
        if self.current_file_path:
            self._load_file(self.current_file_path)

    def _auto_refresh(self):
        if self.current_file_path:
            try:
                self._read_file(self.current_file_path)
            except OSError as exc:
                self.status_label.setText(f"读取失败: {exc}")

    def _clear_display(self):
        self.log_display.clear()
        self.status_label.setText("显示已清空")

    def showEvent(self, event):
        super().showEvent(event)
        if self.current_file_path:
            self._auto_refresh()
            self.refresh_timer.start()

    def hideEvent(self, event):
        self.refresh_timer.stop()
        super().hideEvent(event)


def create_log_viewer() -> LogViewerWindow:
    """创建日志查看器窗口实例"""
    return LogViewerWindow()


def show_log_viewer(file_path: str = None):
    """显示日志查看器
    
    Args:
        file_path: 可选的日志文件路径
    """
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    
    viewer = create_log_viewer()
    
    if file_path and os.path.exists(file_path):
        viewer._load_file(file_path)
    
    viewer.show()
    return app.exec_()


if __name__ == "__main__":
    show_log_viewer()