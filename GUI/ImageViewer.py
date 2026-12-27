from modules.image_io import read_image
import os
import random
import sys
import threading

import cv2
import numpy as np
from PySide6.QtWidgets import (QApplication, QFrame, QAbstractItemView,
                               QHeaderView, QTableWidgetItem, QStyledItemDelegate,QFileDialog)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFontMetrics, QFont

from BasicSystem import const
from GUI.image import Ui_ImageProcessWindow
from qfluentwidgets import Theme, setTheme, TransparentPushButton, InfoBarIcon, Flyout, qconfig
from gettext import gettext as _

from modules.ImageProcessUnit import ImageProcessUnit


def setGlobalFont(families):
    # 1. 修改核心配置中的字体列表
    qconfig.set(qconfig.fontFamilies, families)
    # 2. 强制应用并保存（确保下次启动生效）
    qconfig.save()



def showFlyout(self, target, title, icon, content):
    Flyout.create(
        icon=icon,
        title=title,
        content=content, # 确保这里接收的是字符串 "请检查图片路径是否正确"
        target=target,
        parent=self,
        isClosable=True
    )

def display_image_file_select_window():
    """
    显示图像文件选择窗口。
    """
    # 显示文件选择对话框
    file_dialog = QFileDialog()
    file_dialog.setFileMode(QFileDialog.ExistingFiles)
    file_dialog.setNameFilter(_("图像文件 (*.png *.jpg *.jpeg)"))
    if file_dialog.exec():
        selected_files = file_dialog.selectedFiles()
        return selected_files
    return None


class ElideDelegate(QStyledItemDelegate):
    """自定义委托，用于显示省略号"""

    def __init__(self, parent=None):
        super().__init__(parent)

    def paint(self, painter, option, index):
        # 获取文本
        text = index.data(Qt.DisplayRole)
        if not text:
            return

        # 计算省略后的文本
        fm = QFontMetrics(option.font)
        elided_text = fm.elidedText(text, Qt.ElideRight, option.rect.width() - 10)

        # 绘制文本
        option.text = elided_text
        super().paint(painter, option, index)


class ImageProcessWindow(QFrame, Ui_ImageProcessWindow):
    def __init__(self, files, parent=None):
        super().__init__(parent, Qt.Window)
        self.output_method = None
        self.unit = None
        self.quality = None
        self.ext = None
        self.prefix = None
        self.output_path = None
        self.attachment_data = None
        self.watermark_method = None
        self.worker_thread = None
        self.content = None
        self.setupUi(self)
        self.files = list(files)
        self.path_items = {}
        self.ControlFrame.setMaximumWidth(612)
        self.frame.setMinimumHeight(112)
        self.resize(1020,712)
        self.setWindowTitle(_("图片水印设置"))
        self.ProcessLog.hide()
        self.FileList.setColumnCount(2)
        self.FileList.setHorizontalHeaderLabels([_("文件名"), _("路径")])
        self.FileList.currentItemChanged.connect(self.set_correct_image)
        self.radioButton.setChecked(True)
        self.AddImage.setText("+")
        self.DeleteImage.setText("-")
        self.AddImage.clicked.connect(self.select_new)
        self.DeleteImage.clicked.connect(self.delete_select)
        self.brow = TransparentPushButton()
        self.horizontalLayout_2.addWidget(self.brow)
        self.error_report_call_back = None


        # 设置列宽
        self.setupTableColumns()

        # 设为不可编辑
        self.FileList.setEditTriggers(QAbstractItemView.NoEditTriggers)

        # 添加数据
        self.add_files_to_table()
        self.FileList.selectRow(0)
        self.set_text()
        self.add_bind()
        self.set_correct_choice_for_different_agori()

    def set_text(self):
        self.label.setText(_("文件列表"))
        self.groupBox.setTitle(_("水印算法"))
        self.groupBox_2.setTitle(_("水印参数"))
        self.groupBox_3.setTitle(_("转化设置"))
        self.label_3.setText(_("水印内容"))
        self.label_8.setText(_("输出格式"))
        self.label_11.setText(_("输出方式"))
        self.label_9.setText(_("输出路径"))
        self.label_10.setText(_("文件前缀"))
        self.pushButton_3.setText(_("浏览"))
        self.StartButton.setText(_("开始处理"))
        self.brow.setText(_("浏览"))
        self.comboBox.addItem(_("PNG"),userData="png")
        self.comboBox.addItem(_("JPEG"),userData="jpeg")
        self.comboBox.addItem(_("WEBP"),userData="webp")
        self.comboBox.addItem(_("AVIF"),userData="avif")
        self.pushButton_3.setText(_("浏览"))
        self.comboBox_2.addItem(_("嵌入式EXIF"),userData="exif")
        self.comboBox_2.addItem(_("外部JSON"),userData="json")


    def add_bind(self):
        self.radioButton.toggled.connect(self.set_correct_choice_for_different_agori)
        self.radioButton_2.toggled.connect(self.set_correct_choice_for_different_agori)
        self.radioButton_3.toggled.connect(self.set_correct_choice_for_different_agori)
        self.radioButton_4.toggled.connect(self.set_correct_choice_for_different_agori)
        self.StartButton.clicked.connect(self.run)
        self.brow.clicked.connect(self.select_image)
        self.pushButton_3.clicked.connect(self.select_output_path)


    def select_output_path(self):
        output_path = QFileDialog.getExistingDirectory(self, _("选择输出路径"))
        if output_path:
            self.lineEdit_6.setText(output_path)





    def set_correct_choice_for_different_agori(self):
        self.label_4.show()
        self.label_5.show()
        self.label_6.show()
        self.label_7.show()
        self.lineEdit_4.show()
        self.lineEdit_5.show()
        self.lineEdit_3.show()
        self.lineEdit_2.show()
        self.brow.hide()
        self.label_4.setToolTip(_("在水印提取时使用，建议为9999以下的数字"))
        self.label_5.setToolTip(_("在水印提取时使用，建议为9999以下的数字"))
        self.lineEdit_2.setToolTip(_("例如 “1,9999”即为在1到9999之间取随机数"))
        self.lineEdit_3.setToolTip(_("例如 “1,9999”即为在1到9999之间取随机数"))
        self.lineEdit_2.setPlaceholderText(_("输入以半角逗号分割的数字以在范围内取随机数"))
        self.lineEdit_3.setPlaceholderText(_("输入以半角逗号分割的数字以在范围内取随机数"))
        self.lineEdit.setPlaceholderText(_("请输入嵌入文本"))
        if self.radioButton.isChecked():
            self.label_4.setText(_("图片密码"))
            self.label_5.setText(_("水印密码"))
            self.label_6.hide()
            self.label_7.hide()
            self.lineEdit_4.hide()
            self.lineEdit_5.hide()
            self.brow.show()
            self.lineEdit.setPlaceholderText(_("输入图片路径以嵌入图片，输入文字以嵌入文字"))
        if self.radioButton_3.isChecked():
            self.label_4.hide()
            self.label_5.hide()
            self.label_6.hide()
            self.label_7.hide()
            self.lineEdit_4.hide()
            self.lineEdit_5.hide()
            self.lineEdit_3.hide()
            self.lineEdit_2.hide()
        if self.radioButton_4.isChecked():
            self.label_4.hide()
            self.label_5.hide()
            self.label_6.hide()
            self.label_7.hide()
            self.lineEdit_4.hide()
            self.lineEdit_5.hide()
            self.lineEdit_3.hide()
            self.lineEdit_2.hide()
        if self.radioButton_2.isChecked():
            self.brow.show()
            self.lineEdit.setPlaceholderText(_("输入图片路径以嵌入图片，输入文字以嵌入文字"))
            self.label_4.setText(_("种子1"))
            self.label_5.setText(_("种子2"))
            self.label_6.setText(_("除数1"))
            self.label_7.setText(_("除数2"))
            self.lineEdit_4.setPlaceholderText(_("输入以半角逗号分割的数字以在范围内取随机数"))
            self.lineEdit_5.setPlaceholderText(_("输入以半角逗号分割的数字以在范围内取随机数"))


    def generate_profile(self):
        self.watermark_method = None
        value = self.lineEdit.text()
        picture = self.radioButton_2.isChecked() or (self.radioButton.isChecked() and os.path.isfile(value))
        self.content = read_image(value) if picture else value
        if self.content is None or not value.strip():
            raise ValueError(_("请检查水印内容"))
        if self.radioButton.isChecked():
            self.attachment_data = {
                "img_password": auto_rand(self.lineEdit_2.text()),
                "wm_password": auto_rand(self.lineEdit_3.text())
            }
            if picture:
                self.watermark_method = const.WatermarkAlgorithm.IMAGE_GUOFEI
            else:
                self.watermark_method = const.WatermarkAlgorithm.TEXT_GOUFEI
        elif self.radioButton_2.isChecked():
            self.watermark_method = const.WatermarkAlgorithm.IMAGE_FIREKEEPER
            self.attachment_data = {
                "seed1": auto_rand(self.lineEdit_2.text()),
                "seed2": auto_rand(self.lineEdit_3.text()),
                "mod1": auto_rand(self.lineEdit_4.text()),
                "mod2": auto_rand(self.lineEdit_5.text()),
            }
            if not os.path.exists(self.lineEdit.text()):
                raise ValueError(_("输入路径不存在"))
        elif self.radioButton_3.isChecked():
            self.watermark_method = const.WatermarkAlgorithm.TEXT_FREQM
            self.attachment_data = {
                'method': 'dwtDct',
                'wmType': 'bytes'
            }
        elif self.radioButton_4.isChecked():
            self.watermark_method = const.WatermarkAlgorithm.TEXT_RIVAGAN
            self.attachment_data = {
                'method':'rivaGan',
                'wmType':'bytes'
            }

        self.quality = int(self.horizontalSlider.value())
        if self.comboBox.currentData() == "png":
            self.ext = const.IMAGE_TYPE.PNG
        elif self.comboBox.currentData() == "jpg":
            self.ext = const.IMAGE_TYPE.JPG
        elif self.comboBox.currentData() == "jpeg":
            self.ext = const.IMAGE_TYPE.JPEG
        elif self.comboBox.currentData() == "avif":
            self.ext = const.IMAGE_TYPE.AVIF
        elif self.comboBox.currentData() == "webp":
            self.ext = const.IMAGE_TYPE.WEBP

        self.output_path = self.lineEdit_6.text()
        self.prefix = self.lineEdit_7.text()
        self.output_method = self.comboBox_2.currentData()

    def select_image(self):
        path, _filter = QFileDialog.getOpenFileName(self, "选择图片", "", "图片文件 (*.png *.jpg *.jpeg)")
        if path:
            self.lineEdit.setText(path)

    def select_new(self):
        selected_files = display_image_file_select_window()
        if selected_files:
            self.files.extend(selected_files)
            self.append_rows(selected_files)

    def delete_select(self):
        rows = {item.row() for item in self.FileList.selectedItems()}
        for row in sorted(rows, reverse=True):
            path = self.FileList.item(row, 1).text()
            self.files.remove(path)
            self.FileList.removeRow(row)
        self.path_items = {self.FileList.item(i, 1).text(): self.FileList.item(i, 1)
                           for i in range(self.FileList.rowCount())}

    def append_rows(self, paths):
        table = self.FileList
        sorting = table.isSortingEnabled()
        table.setUpdatesEnabled(False)
        table.setSortingEnabled(False)
        try:
            start = table.rowCount()
            table.setRowCount(start + len(paths))
            for row, path in enumerate(paths, start):
                for col, value in enumerate((os.path.basename(path), path)):
                    item = QTableWidgetItem(value)
                    item.setToolTip(value)
                    table.setItem(row, col, item)
                self.path_items[path] = item
        finally:
            table.setSortingEnabled(sorting)
            table.setUpdatesEnabled(True)
        self.adjust_column_widths()

    def set_correct_image(self):
        entry = self.FileList.item(self.FileList.currentRow(), 1)
        if entry:
            self.ImageView.setImage(entry.text())

    def setupTableColumns(self):
        """设置表格列宽策略"""
        header = self.FileList.horizontalHeader()

        # 设置列宽模式
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # 文件名列
        header.setSectionResizeMode(1, QHeaderView.Interactive)  # 路径列可交互

        # 设置初始列宽
        self.FileList.setColumnWidth(0, 200)  # 文件名列初始宽度
        self.FileList.setColumnWidth(1, 400)  # 路径列初始宽度

        # 设置最小列宽
        header.setMinimumSectionSize(100)

        # 设置表头可排序
        self.FileList.setSortingEnabled(True)

        # 设置行高
        self.FileList.verticalHeader().setDefaultSectionSize(30)

    def add_files_to_table(self):
        self.append_rows(self.files)

    def adjust_column_widths(self):
        """根据内容调整列宽"""
        # 先调整文件名列
        self.FileList.resizeColumnToContents(0)

        # 确保文件名列有合理的最小和最大宽度
        filename_width = self.FileList.columnWidth(0)
        if filename_width < 150:
            self.FileList.setColumnWidth(0, 150)
        elif filename_width > 300:
            self.FileList.setColumnWidth(0, 300)

        # 计算表格可用宽度
        table_width = self.FileList.width()

        # 计算路径列的宽度（表格宽度减去文件名列宽度减去边框等）
        path_width = table_width - self.FileList.columnWidth(0) - 25

        # 确保路径列有最小宽度
        if path_width < 200:
            path_width = 200

        self.FileList.setColumnWidth(1, path_width)

    def resizeEvent(self, event):
        """窗口大小变化时调整列宽"""
        super().resizeEvent(event)
        self.adjust_column_widths()

    def run(self):
        self.ProcessLog.show()
        try:
            self.generate_profile()
        except (ValueError, OSError) as exc:
            showFlyout(self,self.lineEdit,_("配置无效"),InfoBarIcon.ERROR,str(exc))
            return
        if self.worker_thread is not None and self.worker_thread.is_alive():
            return
        self.unit = ImageProcessUnit(
            self.files,
            self.watermark_method,
            self.attachment_data,
            self.output_path,
            self.prefix,
            self.ext,
            self.quality,
            output_method=self.output_method,
            content=self.content
        )
        self.unit.log_emit.connect(self.update_log)
        self.unit.switch_image.connect(self.switch_correct_image)
        self.unit.error_occur.connect(self.display_error_window)
        self.unit.process_over.connect(self.after_process)
        self.worker_thread = threading.Thread(target=self.unit.run)
        self.worker_thread.start()
        self.StartButton.setEnabled(False)

    def update_log(self,log):
        self.ProcessLog.append(log)
    def display_error_window(self,error_frame):
        if self.error_report_call_back:
            ret = [error_frame['error_type']+":"+error_frame['error_message'],error_frame['stack_trace'],([os.path.basename(error_frame['core_dump'])] if error_frame['core_dump'] else [])]
            self.error_report_call_back(ret)

    def after_process(self):
        self.StartButton.setEnabled(True)
        # 清理线程变量（虽然用 is_alive 判断了，但置空是个好习惯）
        self.worker_thread = None
        # 可以在这里弹窗提示“处理完成”
        print("处理完成")

    def switch_correct_image(self, path):
        item = self.path_items.get(path)
        if item is not None:
            self.FileList.setCurrentCell(item.row(), 0)
            self.FileList.scrollToItem(item, QAbstractItemView.PositionAtCenter)


def auto_rand(input_num : str):
    inp = input_num.replace(" ","").replace("\n","").replace("\r","").replace("，",",")
    try:
        num1 = inp.split(",")[0]
        num2 = inp.split(",")[1]
        return random.randint(int(num1),int(num2))
    except:
        try:
            return int(input_num)
        except:
            raise ValueError(f"无法解析随机数范围: {input_num}")

if __name__ == "__main__":
    setTheme(Theme.AUTO)
    setGlobalFont(['Segoe UI', 'Microsoft YaHei', 'PingFang SC'])
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    lists = os.listdir(r"D:\mangatranslation\General\Alice\ORIGIN")
    w = ImageProcessWindow([os.path.join(r"D:\mangatranslation\General\Alice\ORIGIN", file) for file in lists])
    w.show()
    sys.exit(app.exec())