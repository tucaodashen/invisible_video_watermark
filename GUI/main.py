"""
请伟大的早濑优香大人保佑这段代码吧！
"""
import copy
import json
import os.path
from modules import metadata
from pathlib import Path
from updater.aoba_updater import update as stage_release
import random
import sys
import threading
import time
import uuid
from functools import partial
import numpy as np

from BasicSystem.log_client import get_logger
from BasicSystem.paths import data_path
from modules.image_io import read_image, write_image
from GUI.NewVersionFround import Ui_NewVersion
from GUI.NonCW import Ui_NonCriticalError
from GUI.UpScale import Ui_UpScaleAni
from GUI.UserInterfaceErrorFeedback import ErrorFeedbackUi_L
from GUI.log_viewer import LogViewerWindow
from GUI.ImageViewer import ImageProcessWindow
from modules.ImageDecoder import ImageDecoder
from modules.PyAv import extract_video_frames, pixels_of
import av
from modules import GenerateVideo as media
import cv2
from PySide6.QtGui import QPixmap, QImage, QDesktopServices

from BasicSystem import const
from modules import ProcessUnit, multithread_downloader, update_check
from PySide6.QtWidgets import QLabel, QWidget, QMainWindow, QFrame, QTableWidgetItem, QTableWidget, QFileDialog
from PySide6.QtCore import Qt, QTimer, Signal, QUrl
from qfluentwidgets import Flyout, InfoBarIcon, FluentIcon, InfoBar, InfoBarPosition, LineEdit

from GUI.MainWindows import Ui_MainWindow, PROFILES, VIDEO_TYPES, IMAGE_TYPES, Viewer
from PySide6.QtWidgets import QTreeWidgetItem, QSizePolicy, QMenu
from GUI.Setting import Ui_Form as Ui_Setting
from GUI.SetUp import Ui_SetUpNewForm
from GUI.PresetApplyConfirm import Ui_AP_Form
from GUI.RecoverWindow import Ui_Recover_Form
import gettext
from GUI import error_report
from GUI.credit import Ui_Credit
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from modules.audio import AudioPlayer
from modules.ExtractUnit import ExtracUnit
from modules.pltform import get_render_devices
import modules.utility as utility

error_list = []

logger = get_logger("main")

os.environ['OPENCV_IO_ENABLE_OPENEXR'] = 'TRUE'

_ = gettext.gettext
_devices = get_render_devices()





from qfluentwidgets import setTheme, Theme, PrimaryPushButton, setThemeColor
import qdarktheme

def configure_theme(mode):
    setTheme({"dark":Theme.DARK,"light":Theme.LIGHT}.get(mode,Theme.AUTO))
    qdarktheme.setup_theme(mode if mode in ("dark","light") else "auto",custom_colors={"primary":"#4265ed"})
    setThemeColor("#4265ed")


configure_theme(json.loads(data_path("setting.json").read_text(encoding="utf8")).get("Theme") if data_path("setting.json").exists() else "dark")


def non_critical_error_info_bar(self,error):
    content = _("主处理程序疑似发生错误，这一错误可能不会影响程序的运行，但有可能导致对编解码模块的配置异常。")
    w = InfoBar(
        icon=InfoBarIcon.ERROR,
        title=_(f'主程序发生错误:{error[0]}'),
        content=content,
        orient=Qt.Vertical,  # vertical layout
        isClosable=True,
        position=InfoBarPosition.BOTTOM_RIGHT,
        duration=4000,
        parent=self
    )
    def show_detail_window(error):
        detail_window = NonCriticalErrorDetail(error,parent=self)
        detail_window.pushButton.clicked.connect(self.show_error_feedback)
        detail_window.show()

    detail_button = PrimaryPushButton(_("了解详情"))
    detail_button.clicked.connect(lambda : show_detail_window(error))
    w.addWidget(detail_button)
    w.show()





def resize_image_to_fixed_height_simple(image, target_height=216):
    if image is None:
        raise ValueError("Input image is None")
    h, w = image.shape[:2]

    # 计算缩放比例和新宽度
    scale = target_height / h
    new_width = int(w * scale)

    # 缩放图像
    resized = cv2.resize(image, (new_width, target_height))

    # 创建目标画布
    canvas = np.zeros((target_height, 384, 3), dtype=np.uint8)

    # 计算放置位置
    if new_width < 384:
        x_offset = (384 - new_width) // 2
        canvas[:, x_offset:x_offset + new_width] = resized
    else:
        x_offset = (new_width - 384) // 2
        canvas = resized[:, x_offset:x_offset + 384]

    # logger.debug(f"Resized image shape: {canvas.shape}",tags="main:resize_image_to_fixed_height_simple")

    return canvas


def cv2_to_qpixmap(cv_img):
    """将 OpenCV 图像转换为 QPixmap"""
    # 确保图像是连续的内存块
    cv_img = np.ascontiguousarray(cv_img)

    # OpenCV 使用 BGR 格式，Qt 使用 RGB，需要转换
    if len(cv_img.shape) == 3:  # 彩色图像
        # 检查是否是3通道的BGR图像
        if cv_img.shape[2] == 3:
            rgb_image = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb_image.shape
            bytes_per_line = ch * w
            q_img = QImage(rgb_image.data, w, h, bytes_per_line, QImage.Format_RGB888)
        else:
            # 处理4通道图像（如RGBA）
            rgb_image = cv2.cvtColor(cv_img, cv2.COLOR_BGRA2RGBA)
            h, w, ch = rgb_image.shape
            bytes_per_line = ch * w
            q_img = QImage(rgb_image.data, w, h, bytes_per_line, QImage.Format_RGBA8888)
    else:  # 灰度图像
        h, w = cv_img.shape
        # 使用正确的格式和字节对齐
        bytes_per_line = w
        q_img = QImage(cv_img.data, w, h, bytes_per_line, QImage.Format_Grayscale8)

    # 复制数据以避免内存问题
    # logger.debug(f"QImage size: {q_img.size()}",tags="main:cv2_to_qpixmap")
    return QPixmap.fromImage(q_img.copy())


class UpscaleWindow(QWidget,Ui_UpScaleAni):
    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.setWindowTitle(_("超分辨率"))
        self.lineEdit.setPlaceholderText(_("请输入图片路径，若输入目录则会批量处理"))
        self.lineEdit_2.setPlaceholderText(_("请输入输出目录"))
        self.pushButton.setText(_("浏览"))
        self.pushButton_3.setText(_("浏览"))
        self.pushButton_2.setText(_("启动"))
        self.pushButton.clicked.connect(lambda: self.browse_filename(self.lineEdit))
        self.pushButton_3.clicked.connect(lambda: self.browse_output_dir(self.lineEdit_2))
        self.pushButton_2.clicked.connect(self.process)

    def browse_filename(self, lineEdit:LineEdit):
        filename, a_ = QFileDialog.getOpenFileName(self, _("选择文件"), "", _("图片文件 (*.png *.jpg *.jpeg)"))
        if filename:
            lineEdit.setText(filename)

    def browse_output_dir(self, lineEdit:LineEdit):
        dirname = QFileDialog.getExistingDirectory(self, _("选择目录"))
        if dirname:
            lineEdit.setText(dirname)

    def process(self):
        self.pushButton_2.setText(_("处理中..."))
        self.pushButton_2.setEnabled(
                False
        )
        import pyanime4k
        processor = pyanime4k.Processor(
            processor_type="opencl",
            device=0,
            model="acnet-hdn0"
        )
        if len(self.lineEdit.text()) == 0 or len(self.lineEdit_2.text()) == 0:
            InfoBar.error(
                title=_("错误"),
                content=_("请输入图片路径和输出目录"),
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self
            )
            self.pushButton_2.setEnabled(
                True
            )
            self.pushButton_2.setText(_("启动"))
            return
        if os.path.isfile(self.lineEdit.text()) and os.path.exists(self.lineEdit_2.text()):
            src = read_image(self.lineEdit.text())
            if src is None:
                raise ValueError("Input image is None")
            dst = processor(src)
            write_image(filename=os.path.join(self.lineEdit_2.text(), str(os.path.basename(self.lineEdit.text()))), img=dst)
        elif not os.path.isfile(self.lineEdit.text()) and os.path.exists(self.lineEdit_2.text()):
            for file in os.listdir(self.lineEdit.text()):
                if file.endswith(".png") or file.endswith(".jpg") or file.endswith(".jpeg"):
                    src = read_image(os.path.join(self.lineEdit.text(), file))
                    dst = processor(src)
                    write_image(filename=os.path.join(self.lineEdit_2.text(), file), img=dst)
        else:
            InfoBar.error(
                title=_("错误"),
                content=_("输入或输出路径无效"),
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self
            )
            self.pushButton_2.setEnabled(True)
            self.pushButton_2.setText(_("启动"))
            return
        self.pushButton_2.setEnabled(True)
        self.pushButton_2.setText(_("启动"))
        InfoBar.success(
            title=_("处理完成"),
            content=_("Yay!"),
            position=InfoBarPosition.TOP,
            duration=2000,
            parent=self
        )


class SettingUi_L(QFrame,Ui_Setting):
    reload_settings = Signal()
    def __init__(self):
        super().__init__()
        self.log_viewer = None
        self.viewer = None
        self.setupUi(self)
        self.set_text()
        self.credit_window = None
        self.set_slot()
        self.AboutButton.clicked.connect(self.display_credit)
        self.setting_list = {
            "language":"ZH_CN",
            "CompleteNotice":True,
            "DefaultSavePath":"./",
            "OutputStructure":"dir",
            "EnableCoreDump":False,
            "AutoCheckUpdate":True,
            "Theme":"dark"
        }
        if not os.path.exists(data_path("setting.json")):
            self.CB_Theme.setCurrentIndex(self.CB_Theme.findData("dark"))
            self.initial()
        self.load_and_set_correct_optiton()

    def display_credit(self):
        if self.credit_window is None:
            self.credit_window = CreditWindow()
        self.credit_window.show()

    def display_log_window(self):
        if self.log_viewer is None:
            self.log_viewer = LogViewerWindow()
            name = get_log()
            self.log_viewer._load_file(name)
            self.log_viewer.show()
        else:
            self.log_viewer.raise_()
            self.log_viewer.activateWindow()
            self.log_viewer.show()


    def set_text(self):
        self.setWindowTitle(_("设置"))
        self.SettingTitleLabel.setText(_("设置"))
        self.General_label.setText(_("通用设置"))
        self.LanguageLabel.setText(_("语言/Language/言語"))
        self.LanguagecomboBox.addItem(_("中文(简体)"),userData="zh_CN")
        self.LanguagecomboBox.addItem(_("中文(繁體)"),userData="zh_TW")
        self.LanguagecomboBox.addItem(_("English"),userData="en_US")
        self.LanguagecomboBox.addItem(_("日本語"),userData="ja_JP")
        self.CompleteDing.setText(_("完成时声音提醒"))
        self.FileRelatedLabel.setText(_("文件相关设置"))
        self.DefaultSaveDictTextEdit.setPlaceholderText(_("默认保存路径"))
        self.DefaultSaveDictLabel.setText(_("默认保存路径"))
        self.DefaultSaveDictBrowserButton.setText(_("浏览"))
        self.OutputStructureLabel.setText(_("输出结构"))
        self.OutputStructureComboBox.addItem(_("目录"),userData="dir")
        self.OutputStructureComboBox.addItem(_("压缩文件(ZIP)"),userData="zip-file")
        self.SoftwareVersionDetial.setText(_("InvisibleWatermarkToolboxNEXT ParySoftware © 2020-2025 All rights reserved.\nThis software is licensed under the MIT license.\nVersion:{version}").format(version=_(const.__version__)))
        self.DisplayLogLabel.setText(_("显示日志"))
        self.DisplayLogButton.setText(_("显示"))
        self.DumpCoreDataWhenExceptionOccuredLabel.setText(_("发生异常时转储核心数据"))
        self.DumpCoreDataWhenExceptionOccuredCheckBox.setText(_("为保护水印内容，默认关闭原始转储"))
        self.DumpCoreDataWhenExceptionOccuredCheckBox.setEnabled(False)
        self.BugReportLabel.setText(_("报告错误"))
        self.BugReportButton.setText(_("报告"))
        self.VersionLabel.setText(_("版本信息"))
        self.SoftwareVersionLabel.setText(_("软件版本"))
        self.SoftwareVersionCheckButton.setText(_("检查更新"))
        self.CB_Theme.clear()
        self.CB_Theme.addItem(_("深色"),userData="dark")
        self.CB_Theme.addItem(_("浅色"),userData="light")
        self.CB_Theme.addItem(_("系统默认"),userData="system")



    def set_slot(self):
        self.DisplayLogButton.clicked.connect(self.display_log_window)
        self.DefaultSaveDictBrowserButton.clicked.connect(self.set_default_save_path)


    def set_default_save_path(self):
        path = QFileDialog.getExistingDirectory(self, _("选择默认保存路径"))
        if path:
            self.DefaultSaveDictTextEdit.setText(path)

    def load_and_set_correct_optiton(self):
        with open(data_path("setting.json"), "r", encoding="utf-8") as f:
            self.setting_list = json.load(f)
        self.LanguagecomboBox.setCurrentIndex(self.LanguagecomboBox.findData(self.setting_list["language"]))
        self.CompleteDingCheck.setChecked(self.setting_list["CompleteNotice"])
        self.DefaultSaveDictTextEdit.setText(self.setting_list["DefaultSavePath"])
        self.OutputStructureComboBox.setCurrentIndex(self.OutputStructureComboBox.findData(self.setting_list["OutputStructure"]))
        if self.setting_list["EnableCoreDump"] == True:
            self.DumpCoreDataWhenExceptionOccuredCheckBox.setChecked(False)
        else:
            self.DumpCoreDataWhenExceptionOccuredCheckBox.setChecked(False)
        self.CB_autocheck.setChecked(self.setting_list["AutoCheckUpdate"])
        self.CB_Theme.setCurrentIndex(self.CB_Theme.findData(self.setting_list["Theme"]))

    def initial(self):
        self.setting_list["language"] = self.LanguagecomboBox.currentData()
        if self.CompleteDingCheck.isChecked():
            self.setting_list["CompleteNotice"] = True
        else:
            self.setting_list["CompleteNotice"] = False
        self.setting_list["DefaultSavePath"] = self.DefaultSaveDictTextEdit.text()
        self.setting_list["OutputStructure"] = self.OutputStructureComboBox.currentData()
        self.DumpCoreDataWhenExceptionOccuredCheckBox.setChecked(False)
        if self.CB_autocheck.isChecked():
            self.setting_list["AutoCheckUpdate"] = True
        else:
            self.setting_list["AutoCheckUpdate"] = False
        self.setting_list["Theme"] = self.CB_Theme.currentData()
        json_data = json.dumps(self.setting_list, ensure_ascii=False, indent=4)
        with open(data_path("setting.json"), "w", encoding="utf-8") as f:
            f.write(json_data)
        self.reload_settings.emit()

    def closeEvent(self, event):
        self.setting_list["language"] = self.LanguagecomboBox.currentData()
        if self.CompleteDingCheck.isChecked():
            self.setting_list["CompleteNotice"] = True
        else:
            self.setting_list["CompleteNotice"] = False
        self.setting_list["DefaultSavePath"] = self.DefaultSaveDictTextEdit.text()
        self.setting_list["OutputStructure"] = self.OutputStructureComboBox.currentData()
        if self.DumpCoreDataWhenExceptionOccuredCheckBox.isChecked():
            self.setting_list["EnableCoreDump"] = True
        else:
            self.setting_list["EnableCoreDump"] = False
        if self.CB_autocheck.isChecked():
            self.setting_list["AutoCheckUpdate"] = True
        else:
            self.setting_list["AutoCheckUpdate"] = False
        self.setting_list["Theme"] = self.CB_Theme.currentData()
        json_data = json.dumps(self.setting_list, ensure_ascii=False, indent=4)
        with open(data_path("setting.json"), "w", encoding="utf-8") as f:
            f.write(json_data)
        self.reload_settings.emit()
        event.accept()


class CreditWindow(QWidget,Ui_Credit):
    def __init__(self):
        # raise Exception(_("CreditWindow is not implemented"))
        super().__init__()
        self.setupUi(self)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.label_22.setImage("./assets/image/slogan.png")
        self.label_22.scaledToHeight(64)
        self.label_2.setImage("./assets/image/Tucaodashen.png")
        self.label_2.setRadius(50)
        self.label_3.setImage("./assets/image/Chengshi.jpg")
        self.label_3.setRadius(50)
        self.label_4.setText(_("雨泽."))
        self.label_4.setRadius(50)
        self.label_11.setText(("雨泽."))
        self.label_13.setText(const.__version__)
        self.pushButton.clicked.connect(self.jump_to_url)

    def jump_to_url(self):
        QDesktopServices.openUrl(QUrl("https://afdian.com/a/AnkhTheOtherSphere"))



class Preset_Confirm(QFrame,Ui_AP_Form):
    save = Signal(dict)
    save_batch = Signal(list)
    def __init__(self,preset_name,file,parent = None):
        super().__init__(parent,Qt.Window)
        self.setupUi(self)
        self.L_title.setText(_("预设应用确认"))
        self.L_outputPath.setText(_("输出路径"))
        self.L_WatermarkContent.setText(_("水印内容"))
        self.setWindowTitle(_("预设应用确认"))
        self.PB_OP.setText(_("浏览"))
        self.PB_WC.setText(_("浏览"))
        self.Confirm.setText(_("确认"))
        self.Cancel.setText(_("取消"))
        self.preset_name = preset_name
        self.file = file
        self.Confirm.clicked.connect(self.generate_template)
        self.Cancel.clicked.connect(self.close)
        self.PB_OP.clicked.connect(self.select_folder)
        self.PB_WC.clicked.connect(self.select_input)


    def select_folder(self):
        folder_path = QFileDialog.getExistingDirectory(self, _("选择文件夹"))
        if folder_path:
            self.LE_OP.setText(folder_path)

    def select_input(self):
        file_path, __ = QFileDialog.getOpenFileName(self, _("选择文件"), "", _("图片文件 (*.png *.jpg *.jpeg)"))
        if file_path:
            self.LE_WC.setText(file_path)

    def generate_template(self):
        try:
            template = metadata.preset(metadata.read(metadata.preset_path(data_path("preset"), self.preset_name)))
        except (ValueError, TypeError, OSError, KeyError) as exc:
            showFlyout(self, self.LE_WC, InfoBarIcon.ERROR, _("预设无效"), str(exc))
            return
        if not self.LE_OP.text().strip() or not self.LE_WC.text().strip():
            showFlyout(self,self.LE_WC,InfoBarIcon.ERROR,_("请填写水印内容和输出路径"),"")
            return
        if template["watermark_method"] == const.WatermarkAlgorithm.TEXT_RIVAGAN and len(self.LE_WC.text().encode()) != 4:
            showFlyout(self,self.LE_WC,InfoBarIcon.ERROR,_("RivaGAN 水印需要恰好 4 字节"),"")
            return
        if template['watermark_method'] in [const.WatermarkAlgorithm.IMAGE_GUOFEI, const.WatermarkAlgorithm.IMAGE_FIREKEEPER]:
            image = read_image(self.LE_WC.text())
            if image is None:
                showFlyout(self,self.LE_WC,InfoBarIcon.ERROR,_("无法读取水印图片"),"")
                return
            template.update({"output_path": self.LE_OP.text(), "watermark_content": image})
        else:
            template.update({"output_path": self.LE_OP.text(), "watermark_content": str(self.LE_WC.text())})
        if isinstance(self.file, str):
            template.update({"file": self.file})
            self.save.emit(template)
        else:
            self.save_batch.emit([template,self.file])
        self.close()


def get_log():
    from BasicSystem.log_client import session_log

    return str(session_log())


class MainWindow(QMainWindow, Ui_MainWindow):
    thumbnail_status_signal = Signal(str)
    update_button_signal = Signal(bool)
    snw = Signal(list)
    anv = Signal()

    def __init__(self):
        super().__init__()
        self.QueueProgressUpdater = QTimer(self)
        self.freq_detail = QTimer(self)
        self.check_update_timer = QTimer(self)
        self.image_process = None
        self.avatar = None
        self.check_thread = None
        self.update_close = False
        self.new_version_window = None
        self.credit_window = None
        self.error_feedback_ui = None
        self.preference_window = None
        self.upscale_window = None
        self.recover_window = None
        self.played = False
        self.preference_window = SettingUi_L()
        self.audio_player = AudioPlayer()
        self.confirm_preset_form = None
        self.update_image_thread = None
        self.batch_setUp_form = None
        self.error_window = []
        self.setUp_form = None
        self.pu_thread = None
        self.pu = None
        self.preset_list = None
        self.setupUi(self)
        self.set_slot()
        self.setButtons()
        self.temporary = None
        self.thumbnail_status_signal.connect(self.update_status_message)

        self.current_selected_task = None

        self.task_queue = []
        self.task_numbers = count(1)
        self.task_pool = ThreadPoolExecutor(max_workers=1)
        self.QueueProgressUpdater.timeout.connect(self.update_total_progress)
        self.QueueProgressUpdater.start(250)
        self.QueueList.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.thumbnail_cache = {}
        self.row_by_key = {}

        self.started = False
        self.preference_args = {}
        self.load_setting()
        self.update_button_signal.connect(self.set_button_status)

        self.snw.connect(self.show_new_version_window)
        self.anv.connect(self.already_latese)
        if self.preference_args["AutoCheckUpdate"]:
            self.check_update_timer.timeout.connect(self.check_update_from_github)
            self.check_update_timer.setSingleShot(True)
            self.check_update_timer.start(3000)
        self.scan_preset()

    def load_setting(self):
        settings = json.loads(data_path("setting.json").read_text(encoding="utf8"))
        if self.preference_args.get("Theme") != settings.get("Theme"):
            configure_theme(settings.get("Theme"))
            self.apply_colors()
        self.preference_args = settings

    def update_status_message(self, message):
        InfoBar.warning(title=_("提示"), content=message, parent=self, duration=4000)

    def set_slot(self):
        self.QueueList.itemSelectionChanged.connect(self.set_first_selected)
        self.freq_detail.timeout.connect(self.scan_preset)
        self.freq_detail.timeout.connect(self.is_task_over)
        self.freq_detail.start(2500)
        self.QueueProgressUpdater.timeout.connect(self.update_details)
        self.QueueList.setContextMenuPolicy(Qt.CustomContextMenu)
        self.QueueList.customContextMenuRequested.connect(self.show_context_menu)
        self.QueueList.cellDoubleClicked.connect(self.activate_queue_cell)
        self.preference_window.BugReportButton.clicked.connect(self.show_error_feedback)
        self.preference_window.reload_settings.connect(self.load_setting)
        self.preference_window.SoftwareVersionCheckButton.clicked.connect(self.check_update_from_github)

    def show_NCW(self, err):
        error_list.append([err[0], "WARNING", err[1], [], get_log()])
        non_critical_error_info_bar(self, err)

    def display_credit(self):
        if self.credit_window is None:
            self.credit_window = CreditWindow()
        self.credit_window.show()

    def display_preference(self):
        self.preference_window.show()
        self.preference_window.raise_()
        self.preference_window.activateWindow()

    def is_task_over(self):
        if int(self.QueueProgressBar.value()) == 100 and self.started and not self.played:
            if self.preference_args["CompleteNotice"]:
                self.audio_player.load("assets/sound/complete.wav")
                self.audio_player.play()
            self.played = True
            logger.debug(f"Task completed", tags="main:is_task_over")

    def show_recover_window(self):
        self.recover_window = RecoverWindow(self)
        self.recover_window.show()
        logger.debug(f"Recover window shown", tags="main:show_recover_window")

    def browse_files(self):
        files, _filter = QFileDialog.getOpenFileNames(
            self,
            _("选择视频或图片"),
            "",
            _("媒体文件 (*.mp4 *.mkv *.mov *.avi *.png *.jpg *.jpeg *.webp *.avif);;所有文件 (*)"),
        )
        if files:
            self.import_paths(files)

    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, _("选择媒体文件夹"))
        if folder:
            self.import_paths([folder])

    def import_paths(self, paths):
        files = []
        try:
            for path in map(Path, paths):
                for item in sorted(path.iterdir()) if path.is_dir() else [path]:
                    if item.is_file() and item.suffix.lower() in VIDEO_TYPES | IMAGE_TYPES:
                        files.append(str(item.resolve()))
            files = list(dict.fromkeys(files))
            if not files:
                self.update_status_message(_("没有找到支持的视频或图片"))
            elif len(files) == 1:
                self.create_single_task(files)
            else:
                self.add_batch_process(files)
        except (ValueError, OSError, IndexError) as exc:
            self.update_status_message(_("无法读取媒体文件，详情为 ") + str(exc))

    def display_upscale_window(self):
        self.upscale_window = UpscaleWindow()
        self.upscale_window.show()
        logger.debug(f"Upscale window shown", tags="main:display_upscale_window")

    def show_context_menu(self, pos):
        row = self.QueueList.rowAt(pos.y())
        col = self.QueueList.columnAt(pos.x())
        if row < 0 or col < 0:
            return
        self.QueueList.selectRow(row)
        task = self.task_at(row)
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        actions = (
            (FluentIcon.PLAY, _("继续") if task.paused else _("开始"), self.launch_selected_task,
             task.paused or task.state is ProcessUnit.State.WAITING),
            (FluentIcon.PAUSE, _("暂停"), self.suspend_selected_task, task.running),
            (FluentIcon.REMOVE_FROM, _("停止"), self.terminate_selected_task, task.running or task.paused),
            (FluentIcon.DELETE, _("移除"), self.delete_selected_task, not (task.running or task.paused)),
        )
        for icon, title, slot, enabled in actions:
            action = menu.addAction(icon.icon(), title)
            action.setEnabled(enabled)
            action.triggered.connect(partial(slot, row))
        menu.popup(self.QueueList.viewport().mapToGlobal(pos))

    def delete_selected_task(self, row_index, checked=False):
        task = self.task_at(row_index)
        if task.running or task.paused:
            return
        self.task_queue.remove(task)
        self.sync_queue()
        logger.debug(f"Task {task.index} deleted", tags="main:delete_selected_task")

    def task_at(self, row):
        index = int(self.QueueList.item(row, 0).text())
        return next(t for t in self.task_queue if t.index == index)

    def suspend_selected_task(self, row_index, checked=False):
        self.task_at(row_index).suspend()
        self.set_status()

    def launch_selected_task(self, row_index, checked=False):
        self.started, self.played = True, False
        self.submit_task(self.task_at(row_index))
        self.set_status()

    def terminate_selected_task(self, row_index, checked=False):
        self.task_at(row_index).stop()
        self.set_status()

    def scan_preset(self):
        folder = data_path("preset")
        folder.mkdir(exist_ok=True)
        names = sorted(p.stem for p in folder.glob("*.json"))
        if self.preset_list == names:
            return
        self.users.takeChildren()
        self.preset_list = names
        for name in names:
            row = QTreeWidgetItem(self.users, [name])
            row.setIcon(0, self.file_icons["preset"])
        self.users.setExpanded(True)
        self.filter_presets()
        self.presetCount.setText(_("{} 个预设").format(len(names) + len(PROFILES)))

    def create_new_preset(self):
        self.create_single_task(["Dummy"], True)
        logger.debug(f"New preset created", tags="main:create_new_preset")

    def sync_queue(self):
        table = self.QueueList
        self.queueCount.setText(str(len(self.task_queue)))
        table.empty.setVisible(not self.task_queue)
        # Keep matching rows. A deletion only invalidates the affected suffix.
        start = 0
        for task in self.task_queue:
            if start >= table.rowCount() or table.item(start, 0).text() != str(task.index):
                break
            start += 1
        table.setRowCount(start)
        for task in self.task_queue[start:]:
            self.add_to_queue(task)
        if not self.thumbnail_cache:
            self._displayed = None
        self.row_by_key = {task.progress_identify: i for i, task in enumerate(self.task_queue)}
        if self.task_queue:
            table.selectRow(len(self.task_queue) - 1)
        else:
            self.thumbnail_cache.clear()
        self.update_details()
        self.update_total_progress(refresh=False)
        self.refresh_actions()

    def inspect_media(self, path):
        # Decode only the displayed item. Retain at most eight scaled previews.
        stat = os.stat(path)
        key = (path, stat.st_size, stat.st_mtime_ns)
        if key not in self.thumbnail_cache:
            with av.open(str(path)) as source:
                data = media.probe(source)
                frame = next(source.decode(video=0), None)
                if frame is None:
                    raise ValueError(_("无法读取视频首帧"))
                thumb = cv2_to_qpixmap(pixels_of(frame)).scaled(640, 360, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if len(self.thumbnail_cache) >= 8:
                self.thumbnail_cache.pop(next(iter(self.thumbnail_cache)))
            self.thumbnail_cache[key] = (thumb, data)
        return self.thumbnail_cache[key]

    def read_thumbnail(self, path):
        thumb, data = self.inspect_media(path)
        video = media.streams(data, "video")[0]
        audio = media.streams(data, "audio")
        note = f"{video['width']} × {video['height']}   ·   {float(media.frame_rate(video)):.2f} fps   ·   {video['codec_name'].upper()}"
        sound = ", ".join(
            f"{a['codec_name'].upper()}  {a['sample_rate']} Hz  {a['channels']} ch" for a in audio
        )
        return (thumb, note, sound or _("无音轨"))

    def set_status(self):
        for row, task in enumerate(self.task_queue):
            cell = self.QueueList.item(row, 4)
            state = f"{int(task.progress * 100)}%" if task.state is ProcessUnit.State.RUNNING else task.statue
            if cell.text() != state:
                cell.setText(state)
        self.refresh_actions()

    def refresh_actions(self):
        can_start = any(t.state is ProcessUnit.State.WAITING or t.paused for t in self.task_queue)
        active = any(t.running for t in self.task_queue)
        paused = any(t.paused for t in self.task_queue)
        self.StartButton.setEnabled(can_start)
        self.StartButton.setToolTip(_("继续队列") if paused else _("启动队列 (Ctrl+Enter)"))
        self.PauseButton.setEnabled(active)
        self.StopButton.setEnabled(active or paused)

    def selected(self):
        return next((t for t in self.task_queue if t.index == self.current_selected_task), None)

    def output_name(self, task):
        if task.saved_files:
            return str(task.saved_files[0])
        suffix = (
            "zip" if task.preference_args.get("OutputStructure", "dir") != "dir" else task.output_format
        )
        return str(Path(task.output_path) / (task.output_name + "." + suffix))

    def update_details(self):
        choice = self.selected()
        self.openOutput.setEnabled(bool(choice and Path(choice.output_path).is_dir()))
        self.removeTask.setEnabled(bool(choice and not choice.running and not choice.paused))
        task = next((t for t in self.task_queue if t.state is ProcessUnit.State.RUNNING), choice)
        if task is None:
            self._displayed = self._details = None
            self.preview.display(None)
            self.taskBar.setValue(0)
            self.stateLabel.setText(_("空闲"))
            for label in self.values:
                label.setValue("—")
            return
        duration = getattr(task, "final_duration", 0)
        if task.consumed_timer and (task.running or task.paused):
            duration = time.time() - task.consumed_timer
        if getattr(self, "_displayed", None) is not task:
            try:
                self._details = self.read_thumbnail(task.file)
            except (OSError, ValueError, IndexError) as exc:
                self._details = (None, _("无法读取视频"), str(exc))
            self._displayed = task
        thumb, note, sound = self._details
        self.preview.display(getattr(task, "last_preview", thumb))
        self.taskBar.setValue(int(task.progress * 100))
        self.stateLabel.setText(task.statue)
        elapsed = time.strftime("%H:%M:%S", time.gmtime(duration))
        for label, value in zip(self.values, [task.file, self.output_name(task), note, sound, elapsed]):
            label.setValue(value)

    def receive_preview(self, key, frame):
        row = self.row_by_key.get(key)
        if row is not None:
            self.task_queue[row].last_preview = cv2_to_qpixmap(frame)

    def activate_queue_cell(self, row, column):
        task = self.task_at(row)
        if column != 5 or task.state is not ProcessUnit.State.WAITING:
            self.open_selected_output()
            return
        directory = QFileDialog.getExistingDirectory(self, _("选择输出目录"), task.output_path)
        if directory and task.state is ProcessUnit.State.WAITING:
            task.output_path = directory
            item = self.QueueList.item(row, column)
            item.setText(self.output_name(task))
            item.setToolTip(item.text())
            self.update_details()

    def open_selected_output(self, *_args):
        task = self.selected()
        if task and Path(task.output_path).is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(task.output_path).resolve())))

    def remove_selected(self):
        task = self.selected()
        if task and not task.running and not task.paused:
            self.delete_selected_task(self.QueueList.currentRow())

    def jump_to_website(self, url):
        QDesktopServices.openUrl(QUrl(url))

    def show_error_feedback(self):
        if self.error_feedback_ui is None:
            self.error_feedback_ui = ErrorFeedbackUi_L()
        if error_list:
            for i in error_list:
                self.error_feedback_ui.add_error(i[0], i[1], i[2], i[3], i[4])
        self.error_feedback_ui.show()

    def handle_error(self, err, _id, dump_file):
        logger.critical("Task failed", tags="main:MainWindow:handle_error")
        window = error_report.ErrorReportDialog(error=err, dump_file=dump_file)
        window.error_signal.connect(self.show_error_feedback)
        self.error_window.append(window)
        error_list.append([err[0], "CRITICAL", err[1], dump_file, get_log()])
        self.error_window[-1].show()
        self.set_status()

    def receive_preset(self, preset, name):
        form = self.sender() or self
        try:
            data_path("preset").mkdir(exist_ok=True)
            metadata.save_preset(metadata.preset_path(data_path("preset"), name), preset)
        except (ValueError, TypeError, OSError) as exc:
            showFlyout(
                form,
                getattr(form, "LE_PresetName", self.PresentList),
                InfoBarIcon.ERROR,
                _("预设保存失败"),
                str(exc),
            )
            return
        if form is self.setUp_form and form.PB_Confirm.isHidden():
            form.close()
        self.scan_preset()
        logger.info(f"Preset {name} saved successfully", tags="main:save_preset")

    def create_single_task(self, files, preset=False):
        if len(files) > 1:
            showFlyout(self, self.QueueList, InfoBarIcon.WARNING, _("请勿拖入多个文件"), _("非法操作"))
        else:
            if not preset:
                file = files[0]
                if file.lower().endswith((".mp4", ".mkv", ".mov", ".avi")):
                    self.setUp_form = CreateNewProject(file, self)
                    self.setUp_form.setWindowModality(Qt.ApplicationModal)
                    self.setUp_form.show()
                    self.setUp_form.complete.connect(self.save_profile)
                    self.setUp_form.create_preset.connect(self.receive_preset)
                elif file.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".avif")):
                    self.image_process = ImageProcessWindow([file], self)
                    self.image_process.error_report_call_back = self.image_error_callback
                    # self.image_process.setWindowModality(Qt.ApplicationModal)
                    self.image_process.show()
            else:
                file = files[0]
                self.setUp_form = CreateNewProject(file, self)
                self.setUp_form.setWindowModality(Qt.ApplicationModal)
                self.setUp_form.prepare_preset()
                self.setUp_form.show()
                self.setUp_form.create_preset.connect(self.receive_preset)

    def image_error_callback(self, err):
        logger.critical("Task failed", tags="main:MainWindow:image_error_callback")
        window = error_report.ErrorReportDialog(error=err, dump_file=err[2])
        window.error_signal.connect(self.show_error_feedback)
        self.error_window.append(window)
        error_list.append([err[0], "CRITICAL", err[1], err[2], get_log()])
        self.error_window[-1].show()

    def add_batch_process(self, files):
        img = []
        vd = []
        for i in files:
            if i.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".avif")):
                img.append(i)
            elif i.lower().endswith((".mp4", ".mkv", ".mov", ".avi")):
                vd.append(i)
        if img:
            # 设为独立窗口
            self.image_process = ImageProcessWindow(img, self)
            self.image_process.error_report_call_back = self.image_error_callback
            # self.image_process.setWindowModality(Qt.ApplicationModal)
            self.image_process.show()
        if vd:
            self.batch_setUp_form = CreateNewProject(vd, self)
            self.batch_setUp_form.setWindowModality(Qt.ApplicationModal)
            self.batch_setUp_form.show()
            self.batch_setUp_form.complete.connect(self.set_batch_file)
            self.batch_setUp_form.create_preset.connect(self.receive_preset)

    # 处理批量模板任务的函数，但是以前的名字和qt内部函数冲突。WTF？？？
    def idkwant_but_the_function_name_have_conflict_with_qt(self, arg):
        self.set_batch_file([arg[0], arg[1]])
        self.confirm_preset_form.close()

    def rec_pre(self, args):
        self.save_profile(args)
        self.confirm_preset_form.close()

    def set_batch_file(self, preset_data=None):
        if not preset_data:
            args = self.batch_setUp_form.save_watermark_profile()
        else:
            args = preset_data[0]
        origin = copy.deepcopy(args)
        used = set()
        if not preset_data:
            meiji_obj = self.batch_setUp_form.file_path
        else:
            meiji_obj = copy.deepcopy(preset_data[1])
        for i in meiji_obj:
            stem = Path(i).stem
            name = stem
            suffix = 2
            while name.casefold() in used:
                name = f"{stem}-{suffix}"
                suffix += 1
            used.add(name.casefold())
            args = dict(origin, file=i, output_path=os.path.join(origin["output_path"], name))
            self.temporary = ProcessUnit.ProcessUnit(i)
            self.temporary.set_args(**args)
            self.temporary.index = next(self.task_numbers)
            self.temporary.progress_identify = str(uuid.uuid4())
            self.temporary.dump_uuid = str(uuid.uuid4())

            self.task_queue.append(self.temporary)
        if not preset_data:
            self.batch_setUp_form.close()
        self.sync_queue()

    def save_profile(self, preset=None):
        if not preset:
            templ = self.setUp_form.save_watermark_profile()
        else:
            templ = preset
        self.temporary = ProcessUnit.ProcessUnit(templ["file"])
        self.temporary.set_args(**templ)
        self.temporary.index = next(self.task_numbers)
        self.temporary.progress_identify = str(uuid.uuid4())
        self.temporary.dump_uuid = str(uuid.uuid4())
        self.task_queue.append(self.temporary)
        if not preset:
            self.setUp_form.close()
        self.sync_queue()

    def setButtons(self):
        self.error_window = []
        self.StartButton.clicked.connect(self.start_all_task)
        self.StopButton.clicked.connect(self.queue_stop)
        self.PauseButton.clicked.connect(self.queue_suspend)
        self.CreatePresentButton.clicked.connect(self.create_new_preset)
        self.DeletePresentButton.clicked.connect(self.remove_selected_preset)

    def start_all_task(self):
        self.started = True
        self.played = False
        self.queue_start()

    def submit_task(self, task):
        if task.paused:
            task.resume()
        elif task.enqueue():
            task.update_progress.connect(self.update_queue_percentage)
            task.OccurError.connect(self.handle_error)
            task.preview.connect(self.receive_preview)
            self.task_pool.submit(task.run)

    def queue_start(self, resume_task=False):
        for task in self.task_queue:
            self.submit_task(task)
        self.set_status()

    def queue_suspend(self):
        for task in self.task_queue:
            task.suspend()
        self.set_status()

    def queue_stop(self):
        for task in self.task_queue:
            if task.running or task.paused:
                task.stop()
        self.set_status()

    def set_first_selected(self):
        all = self.get_selected_rows()
        if all:
            row = all[0]
            item = self.QueueList.item(row, 0)
            if item:
                self.current_selected_task = int(item.text())
                self.update_details()
        else:
            self.current_selected_task = None
            self.update_details()

    def get_selected_rows(self):
        """获取所有选中的行号"""
        selected_ranges = self.QueueList.selectedRanges()
        selected_rows = set()  # 使用集合避免重复

        for range_ in selected_ranges:
            selected_rows.update(range(range_.topRow(), range_.bottomRow() + 1))

        return sorted(selected_rows)  # 返回排序后的列表

    def start_selected_task(self):
        for row in self.get_selected_rows():
            self.launch_selected_task(row)

    def browse_for_preset(self, *args):
        if not self.applyBtn.isEnabled():
            return
        paths = [p for p in self.selected_files() if Path(p).suffix.lower() in VIDEO_TYPES]
        if not paths:
            paths, _filter = QFileDialog.getOpenFileNames(
                self, _("选择视频"), str(self.directory), _("视频文件 (*.mp4 *.mov *.avi *.mkv)")
            )
        if paths:
            self.import_preset_files(paths)

    def import_preset_files(self, paths):
        item = self.PresentList.currentItem()
        if not item or not item.parent() or not paths:
            return
        if not all(Path(p).suffix.lower() in VIDEO_TYPES for p in paths):
            self.update_status_message(_("预设仅适用于视频文件"))
            return
        if item.parent() is self.builtins:
            profile = PROFILES[item.data(0, Qt.UserRole)]
            self.import_paths(paths)
            if len(paths) == 1:
                form = self.setUp_form
            else:
                form = self.batch_setUp_form
            if not form or not form.isVisible():
                return
            form.CB_VideoExportFormat.setCurrentText(profile[1])
            form.LE_BitRate.setText(profile[2])
            form.LE_MaxBitRate.setText(profile[3])
            return
        name = item.text(0)
        single = len(paths) == 1
        form = Preset_Confirm(name, paths[0] if single else paths, self)
        self.confirm_preset_form = form
        form.setWindowModality(Qt.ApplicationModal)
        if single:
            form.save.connect(self.rec_pre)
        else:
            form.save_batch.connect(self.set_batch_file)
        form.show()

    def get_current_selection(self):
        item = self.PresentList.currentItem()
        return item.text(0) if item and item.parent() is self.users else None

    def update_queue_percentage(self, value, msg, id_uuid):
        row = self.row_by_key.get(id_uuid)
        if row is not None:
            task = self.task_queue[row]
            state = f"{int(value * 100)}%" if task.state is ProcessUnit.State.RUNNING else task.statue
            self.QueueList.item(row, 4).setText(state)

    def remove_selected_preset(self):
        from PySide6.QtWidgets import QMessageBox

        name = self.get_current_selection()
        if (
            name
            and QMessageBox.question(self, _("删除预设"), _("确认删除预设「{}」？").format(name))
            == QMessageBox.Yes
        ):
            metadata.preset_path(data_path("preset"), name).unlink(missing_ok=True)
            self.scan_preset()

    def update_total_progress(self, refresh=True):
        if refresh:
            self.refresh_actions()
        progress = sum(t.progress for t in self.task_queue)
        self.QueueProgressBar.setValue(int(100 * progress / max(len(self.task_queue), 1)))

    def add_to_queue(self, task):
        algorithms = {
            const.WatermarkAlgorithm.TEXT_GOUFEI: "GuoFei",
            const.WatermarkAlgorithm.IMAGE_GUOFEI: "GuoFei",
            const.WatermarkAlgorithm.IMAGE_FIREKEEPER: "FireKeeper",
            const.WatermarkAlgorithm.TEXT_FREQM: "DWT-DCT",
            const.WatermarkAlgorithm.TEXT_RIVAGAN: "RivaGAN",
        }
        row = self.QueueList.rowCount()
        self.QueueList.insertRow(row)
        for column, value in enumerate(
            [
                str(task.index),
                Path(task.file).name,
                task.output_format.upper(),
                algorithms.get(task.watermark_method, "—"),
                task.statue,
                self.output_name(task),
            ]
        ):
            item = QTableWidgetItem(value)
            item.setToolTip(task.file if column == 1 else value)
            if column == 1:
                item.setIcon(self.file_icons["film"])
            if column == 5:
                item.setForeground(self.output_color)
            self.QueueList.setItem(row, column, item)

    def closeEvent(self, event):
        # 1. 日志记录
        status_msg = _("正在关闭！请勿手动关闭此窗口！")
        if self.update_close:
            status_msg += _("软件将会自动更新！")
        logger.success(status_msg, tags="main:closeEvent")

        try:
            sub_windows = [
                self.credit_window,
                self.new_version_window,
                self.error_feedback_ui,
                self.preference_window,
                self.upscale_window,
                self.recover_window,
                self.confirm_preset_form,
                self.setUp_form,
                self.batch_setUp_form,
                self.image_process,
            ]
            for window in sub_windows:
                if window is not None:
                    window.close()

            if self.error_window:
                for window in self.error_window:
                    window.close()

        except Exception as e:
            logger.error(f"关闭子窗口时发生错误: {e}")

        finally:
            for timer in (self.QueueProgressUpdater, self.freq_detail, self.check_update_timer):
                timer.stop()
            for task in self.task_queue:
                task.stop()
            self.task_pool.shutdown(wait=False, cancel_futures=True)
            if self.preference_window.log_viewer:
                self.preference_window.log_viewer.close()

            event.accept()

    def set_button_status(self, status):
        self.preference_window.SoftwareVersionCheckButton.setEnabled(status)

    def show_new_version_window(self, data):
        self.new_version_window = check_update(data[0], data[1], data[2])
        self.new_version_window.show()

    def check_update_from_github(self):
        if self.check_thread is None:
            self.check_thread = threading.Thread(target=self._check_update_from_github)
            self.check_thread.start()

    def already_latese(self):
        showFlyout(
            self,
            self.preference_window.SoftwareVersionCheckButton,
            InfoBarIcon.SUCCESS,
            _("已检查最新版本"),
            _("当前版本为最新版本"),
        )

    def _check_update_from_github(self):
        self.update_button_signal.emit(False)
        try:
            ignore = data_path("ignore_version.txt")
            release = update_check.latest(
                ignore.read_text(encoding="utf-8") if ignore.exists() else "",
                metadata_only=not update_check.can_install(Path(sys.argv[0]).resolve().parent),
            )
            if release:
                self.snw.emit(release)
            else:
                self.anv.emit()
        except Exception as exc:
            self.thumbnail_status_signal.emit(_("检查更新失败：") + str(exc))
        finally:
            self.update_button_signal.emit(True)
            self.check_thread = None


class CreateNewProject(QFrame, Ui_SetUpNewForm):
    complete = Signal()
    create_preset = Signal(dict, str)

    def __init__(self, file_path, parent=None):
        super().__init__(parent, Qt.Window)
        self.video_length = None
        self.setupUi(self)
        self.render_device = {name: kind for name, kind in _devices.items() if self.encoders(kind)}
        self.set_text()
        self.set_connections()
        self.initial_CB()
        self.prev_review = None
        self.detail_timer = QTimer(self)
        self.template = None
        self.file_path = file_path
        self.PB_Confirm.clicked.connect(self.completed)
        self.PB_saveaspreset.clicked.connect(self.generate_preset)
        self.detail_timer.timeout.connect(self.display_detail)
        self.detail_timer.start(300)
        self.CB_MultiProcess.setChecked(True)
        self.CB_MultiProcess.setEnabled(True)
        self.L_D_OutputPath.setText("")
        self.L_D_CalculateOccupation.setText("")
        self.PB_wmcontent.clicked.connect(self.select_image)
        if os.path.exists(data_path("setting.json")):
            with open(data_path("setting.json"), "r", encoding="utf-8") as f:
                self.preference_args = json.load(f)
        self.LE_VideoExportPath.setText(self.preference_args["DefaultSavePath"])
        self.PB_VideoExportPath.clicked.connect(self.set_out_path)
        path = file_path if isinstance(file_path, str) else file_path[0]
        self.source_info = parent.inspect_media(path) if os.path.isfile(path) and parent else None
        self.optimize_max_process_count()
        self.layout_project()

    def layout_project(self):
        self.setWindowTitle(_("视频水印设置"))
        self.resize(990, 690)
        self.horizontalLayout_22.setStretch(0, 6)
        self.horizontalLayout_22.setStretch(1, 4)
        self.scrollArea.setMinimumWidth(470)
        self.scrollArea.setFrameShape(QFrame.NoFrame)
        self.verticalLayout_7.setContentsMargins(4, 2, 12, 6)
        self.verticalLayout_7.setSpacing(12)
        self.verticalLayout_8.setSpacing(12)
        self.verticalLayout_8.setContentsMargins(16, 16, 16, 16)
        self.verticalLayout_7.addWidget(self.F_VideoExport)
        self.verticalLayout_7.addWidget(self.F_VideoEncoder)
        self.verticalLayout_7.addWidget(self.F_Present)
        self.horizontalLayout_22.setSpacing(12)
        self.L_CreateProject.setText(_("视频水印设置"))
        self.L_SliceLength.setText(_("帧缓冲上限"))
        self.SB_Slicelength.setMaximum(32)
        self.SB_MultiProcess.setRange(1, 32)
        self.SB_SamplerTimes.setValue(10)
        self.LE_WatermarkContent.setPlaceholderText(_("文字内容或图片文件路径"))
        self.LE_VideoExportPath.setPlaceholderText(_("选择输出目录"))
        self.LE_PresetName.setPlaceholderText(_("预设名称"))
        self.PB_Cancel.clicked.connect(self.close)
        self.PB_Confirm.setText(_("添加到队列"))
        self.L_S_DetailArgs.setText(_("编码摘要"))
        self.L_S_CalculateOccupation.setText(_("视频估算大小"))
        self.L_D_OutputPath.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.TB_S_Detail.setFrameShape(QFrame.NoFrame)
        self.TB_S_Detail.setStyleSheet("QTextBrowser {background:transparent;border:none;font-size:13px}")
        self.L_PreviewImage.hide()
        self.monitor = Viewer()
        self.monitor.setStyleSheet("background:#101010;color:#aaa")
        self.monitor.setMinimumHeight(150)
        self.verticalLayout_8.insertWidget(0, self.monitor, 1)
        self.verticalLayout_8.setStretchFactor(self.TB_S_Detail, 1)
        path = self.file_path if isinstance(self.file_path, str) else self.file_path[0]
        if os.path.isfile(path):
            if self.source_info:
                thumb, info = self.source_info
                self.video_length = info["format"].get("duration") or media.streams(info,"video")[0].get("duration",0)
                self.monitor.display(thumb)
            else:
                self.video_length = media.duration(path)
                self.monitor.display(cv2_to_qpixmap(extract_video_frames(path, [0])[0]))
            self.L_CreateProject.setText(
                _("视频水印设置")
                if isinstance(self.file_path, str)
                else _("批量设置 · {} 个视频").format(len(self.file_path))
            )
        else:
            self.monitor.hide()
        self.display_detail()

    def prepare_preset(self):
        self.setWindowTitle(_("新建预设"))
        self.L_CreateProject.setText(_("新建预设"))
        for widget in (
            self.PB_Confirm,
            self.L_WatermarkContent,
            self.LE_WatermarkContent,
            self.PB_wmcontent,
            self.L_VideoExportPath,
            self.LE_VideoExportPath,
            self.PB_VideoExportPath,
            self.L_S_OutputPath,
            self.L_D_OutputPath,
            self.L_S_CalculateOccupation,
            self.L_D_CalculateOccupation,
        ):
            widget.hide()
        self.verticalLayout_7.removeWidget(self.F_Present)
        self.verticalLayout_8.insertWidget(0, self.F_Present)
        self.LE_PresetName.setFocus()

    def closeEvent(self, event):
        parent = self.parent()
        for name in ("setUp_form", "batch_setUp_form"):
            if getattr(parent, name, None) is self:
                setattr(parent, name, None)
        self.detail_timer.stop()
        self.deleteLater()
        super().closeEvent(event)

    def hideEvent(self, event):
        self.detail_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        self.detail_timer.start()
        super().showEvent(event)

    def optimize_max_process_count(self):
        path = self.file_path if isinstance(self.file_path, str) else self.file_path[0]
        total_frame_count = 300
        if os.path.isfile(path):
            video = media.streams(self.source_info[1] if self.source_info else media.probe(path), "video")[0]
            total_frame_count = video["nb_frames"] or total_frame_count
        total_cpu_cores = max(1, min(61, int(utility.get_cpu_count() // 1.5)))
        slice_length = max(1, total_frame_count // total_cpu_cores)
        logger.debug(
            f"Calculated the most effective configuration with {total_cpu_cores} and {slice_length} slice length.",
            tags="CreateNewProject:optimize_max_process_count",
        )
        self.SB_MultiProcess.setValue(total_cpu_cores)
        self.SB_Slicelength.setValue(slice_length)

    def completed(self):
        if self.check_validity():
            self.complete.emit()
            self.hide()

    def select_image(self):
        path = QFileDialog.getOpenFileName(
            self, _("选择水印图片"), os.path.expanduser("~"), "图片文件 (*.png *.jpg *.jpeg)"
        )
        if path[0]:
            self.LE_WatermarkContent.setText(path[0])

    def display_detail(self):
        # Only render display fields. Never include the watermark or its recovery keys.
        destination = self.LE_VideoExportPath.text()
        self.L_D_OutputPath.setToolTip(destination)
        self.L_D_OutputPath.setText(
            self.L_D_OutputPath.fontMetrics().elidedText(
                destination or _("未选择"), Qt.ElideMiddle, self.L_D_OutputPath.width()
            )
        )
        estimate = "—"
        if (
            self.video_length
            and isinstance(self.file_path, str)
            and "DXV" not in self.CB_VideoEncoder.currentText()
        ):
            try:
                estimate = f"{media.rate_bits(self.LE_BitRate.text()) * self.video_length / 8e6:.2f} MB"
            except ValueError:
                pass
        self.L_D_CalculateOccupation.setText(estimate)
        settings = [
            (_("算法"), self.CB_WatermarkAgori.currentText()),
            (_("采样"), self.CB_Sampler.currentText()),
            (_("格式"), self.CB_VideoExportFormat.currentText()),
            (_("编码器"), self.CB_VideoEncoder.currentText()),
            (
                _("目标码率"),
                self.LE_BitRate.text() if "DXV" not in self.CB_VideoEncoder.currentText() else "—",
            ),
        ]
        if self.video_length:
            settings.insert(0, (_("源时长"), f"{self.video_length:.2f} s"))
        summary = "\n\n".join(f"{label}\t{value}" for label, value in settings)
        if summary != self.prev_review:
            self.TB_S_Detail.setPlainText(summary)
            self.prev_review = summary

    def save_watermark_profile(self):
        self.generate_profile()
        return self.template

    def generate_preset(self):
        if self.check_validity(for_preset=True):
            self.generate_profile(for_preset=True)
            self.create_preset.emit(self.template, self.LE_PresetName.text().strip())

    @staticmethod
    def bounds(field):
        parts = [int(value) for value in field.text().split(",")]
        if len(parts) not in (1, 2) or not 0 <= parts[0] <= parts[-1] < 2**32:
            raise ValueError("Invalid parameter range")
        return parts[0], parts[-1]

    def generate_profile(self, for_preset=False):
        file = self.file_path
        FFmpegTune = FFmpegPresent = manual_sample_sheet = None
        two_pass = None

        def parameter(field):
            low, high = self.bounds(field)
            return low if low == high else random.randint(low, high)

        methods = const.WatermarkAlgorithm
        index = self.CB_WatermarkAgori.currentIndex()
        if index == 0:
            watermark_method = methods.IMAGE_GUOFEI if self.CB_IW.isChecked() else methods.TEXT_GOUFEI
            attachment_data = dict(
                img_password=parameter(self.LE_wmpara1), wm_password=parameter(self.LE_wmpara2)
            )
        elif index == 1:
            watermark_method = methods.IMAGE_FIREKEEPER
            attachment_data = dict(
                seed1=parameter(self.LE_wmpara1),
                seed2=parameter(self.LE_wmpara2),
                mod1=parameter(self.LE_wmpara3),
                mod2=parameter(self.LE_wmpara4),
            )
        else:
            watermark_method = methods.TEXT_FREQM if index == 2 else methods.TEXT_RIVAGAN
            attachment_data = dict(method="dwtDct" if index == 2 else "rivaGan", wmType="bytes")
        watermark_content = None if for_preset else self.LE_WatermarkContent.text()
        if not for_preset and self.CB_IW.isChecked():
            watermark_content = read_image(watermark_content)
        output_name = "embedded"
        output_path = str(self.LE_VideoExportPath.text())
        slice_length = int(self.SB_Slicelength.value())
        sample_times = int(self.SB_SamplerTimes.value())
        sample_extend = int(self.SB_FrameExtend.value())
        if self.CB_MultiProcess.isChecked():
            if int(self.SB_MultiProcess.value()) <= 61:
                multi_process = int(self.SB_MultiProcess.value())
            else:
                multi_process = 61
        else:
            multi_process = 1
        if int(self.CB_Sampler.currentIndex()) == 0:
            sample_type = const.SamplerType.RANDOM
        elif int(self.CB_Sampler.currentIndex()) == 1:
            sample_type = const.SamplerType.AVERAGE
        elif int(self.CB_Sampler.currentIndex()) == 2:
            sample_type = const.SamplerType.MANUAL
            manual_sample_sheet = str(self.LE_SamplerSheet.text())
        elif int(self.CB_Sampler.currentIndex()) == 3:
            sample_type = const.SamplerType.FULL

        current_device = self.CB_RenderDevices.currentText()
        if self.render_device[current_device] == "cpu":
            if "DXV" in str(self.CB_VideoEncoder.currentText()):
                FFmpegEncoder = const.Encoder.Resolume_DXV
            else:
                FFmpegEncoder = const.Encoder.X264

        elif self.render_device[current_device] == "nvidia":
            if "H.264" in str(self.CB_VideoEncoder.currentText()):
                FFmpegEncoder = const.Encoder.NVIDIA_H264
            elif "HEVC" in str(self.CB_VideoEncoder.currentText()):
                FFmpegEncoder = const.Encoder.NVIDIA_HEVC
            elif "AV1" in str(self.CB_VideoEncoder.currentText()):
                FFmpegEncoder = const.Encoder.NVIDIA_AV1
        elif self.render_device[current_device] == "amd":
            if "H.264" in str(self.CB_VideoEncoder.currentText()):
                FFmpegEncoder = const.Encoder.AMD_H264
            elif "HEVC" in str(self.CB_VideoEncoder.currentText()):
                FFmpegEncoder = const.Encoder.AMD_HEVC
        if int(self.CB_BitRateControl.currentIndex()) == 0:
            bitrate_control = const.BitRateControl.VBR
        elif int(self.CB_BitRateControl.currentIndex()) == 1:
            bitrate_control = const.BitRateControl.CBR

        MaximumBitRate = str(self.LE_MaxBitRate.text())
        TargetBitRate = str(self.LE_BitRate.text())
        if self.CB_VideoExportFormat.text() == "MP4":
            output_format = "mp4"
        elif self.CB_VideoExportFormat.currentText() == "MKV":
            output_format = "mkv"
        elif self.CB_VideoExportFormat.text() == "MOV":
            output_format = "mov"
        if self.render_device[current_device] == "cpu":
            if str(self.CB_FFmpegPresent.text()) == "PLACEBO":
                FFmpegPresent = const.FFmpegPreset.X264_PLACEBO
            elif str(self.CB_FFmpegPresent.text()) == "VERYSLOW":
                FFmpegPresent = const.FFmpegPreset.X264_VERYSLOW
            elif str(self.CB_FFmpegPresent.text()) == "SLOWER":
                FFmpegPresent = const.FFmpegPreset.X264_SLOWER
            elif str(self.CB_FFmpegPresent.text()) == "SLOW":
                FFmpegPresent = const.FFmpegPreset.X264_SLOW
            elif str(self.CB_FFmpegPresent.text()) == "MEDIUM":
                FFmpegPresent = const.FFmpegPreset.X264_MEDIUM
            elif str(self.CB_FFmpegPresent.text()) == "FAST":
                FFmpegPresent = const.FFmpegPreset.X264_FAST
            elif str(self.CB_FFmpegPresent.text()) == "FASTER":
                FFmpegPresent = const.FFmpegPreset.X264_FASTER
            elif str(self.CB_FFmpegPresent.text()) == "VERYFAST":
                FFmpegPresent = const.FFmpegPreset.X264_VERYFAST
            elif str(self.CB_FFmpegPresent.text()) == "SUPERFAST":
                FFmpegPresent = const.FFmpegPreset.X264_SUPERFAST
            elif str(self.CB_FFmpegPresent.text()) == "ULTRAFAST":
                FFmpegPresent = const.FFmpegPreset.X264_UlTRAFAST

            if str(self.CB_Tune.text()) == "FILM":
                FFmpegTune = const.FFmpegTune.X264_FILM
            elif str(self.CB_Tune.text()) == "ANIMATION":
                FFmpegTune = const.FFmpegTune.X264_ANIMATION
            elif str(self.CB_Tune.text()) == "GRAIN":
                FFmpegTune = const.FFmpegTune.X264_GRAIN
            elif str(self.CB_Tune.text()) == "STILLIMAGE":
                FFmpegTune = const.FFmpegTune.X264_STILLIMAGE
            elif str(self.CB_Tune.text()) == "PSNR":
                FFmpegTune = const.FFmpegTune.X264_PSNR
            elif str(self.CB_Tune.text()) == "SSIM":
                FFmpegTune = const.FFmpegTune.X264_SSIM
            elif str(self.CB_Tune.text()) == "FASTDECODE":
                FFmpegTune = const.FFmpegTune.X264_FASTDECODE
            elif str(self.CB_Tune.text()) == "ZEROLATENCY":
                FFmpegTune = const.FFmpegTune.X264_ZEROLANTENCY
        elif self.render_device[current_device] == "nvidia":
            if int(self.CB_EncodePattern.currentIndex()) == 0:
                two_pass = False
            else:
                two_pass = True
            if str(self.CB_FFmpegPresent.currentText()) == "P1":
                FFmpegPresent = const.FFmpegPreset.NVIDIA_P1
            elif str(self.CB_FFmpegPresent.currentText()) == "P2":
                FFmpegPresent = const.FFmpegPreset.NVIDIA_P2
            elif str(self.CB_FFmpegPresent.currentText()) == "P3":
                FFmpegPresent = const.FFmpegPreset.NVIDIA_P3
            elif str(self.CB_FFmpegPresent.currentText()) == "P4":
                FFmpegPresent = const.FFmpegPreset.NVIDIA_P4
            elif str(self.CB_FFmpegPresent.currentText()) == "P5":
                FFmpegPresent = const.FFmpegPreset.NVIDIA_P5
            elif str(self.CB_FFmpegPresent.currentText()) == "P6":
                FFmpegPresent = const.FFmpegPreset.NVIDIA_P6
            elif str(self.CB_FFmpegPresent.currentText()) == "P7":
                FFmpegPresent = const.FFmpegPreset.NVIDIA_P7
            if "H.264" in str(self.CB_VideoEncoder.currentText()):
                if str(self.CB_Tune.text()) == "High Quality":
                    FFmpegTune = const.FFmpegTune.NV_H264_HQ
                elif str(self.CB_Tune.text()) == "Low Latency":
                    FFmpegTune = const.FFmpegTune.NV_H264_LL
                elif str(self.CB_Tune.text()) == "Super Low Latency":
                    FFmpegTune = const.FFmpegTune.NV_H264_SLL
            elif "HEVC" in str(self.CB_VideoEncoder.currentText()):
                if str(self.CB_Tune.text()) == "Super High Quality":
                    FFmpegTune = const.FFmpegTune.NV_H265_SHQ
                elif str(self.CB_Tune.text()) == "High Quality":
                    FFmpegTune = const.FFmpegTune.NV_H265_HQ
                elif str(self.CB_Tune.text()) == "Low Latency":
                    FFmpegTune = const.FFmpegTune.NV_H265_LL
                elif str(self.CB_Tune.text()) == "Super Low Latency":
                    FFmpegTune = const.FFmpegTune.NV_H265_SLL
            elif "AV1" in str(self.CB_VideoEncoder.currentText()):
                if str(self.CB_Tune.text()) == "Super High Quality":
                    FFmpegTune = const.FFmpegTune.NV_AV1_SHQ
                elif str(self.CB_Tune.text()) == "High Quality":
                    FFmpegTune = const.FFmpegTune.NV_AV1_HQ
                elif str(self.CB_Tune.text()) == "Low Latency":
                    FFmpegTune = const.FFmpegTune.NV_AV1_LL
                elif str(self.CB_Tune.text()) == "Super Low Latency":
                    FFmpegTune = const.FFmpegTune.NV_AV1_SLL
        elif self.render_device[current_device] == "amd":
            if self.CB_FFmpegPresent.currentData() == "quality":
                FFmpegPresent = const.FFmpegPreset.AMD_QUALITY
            elif self.CB_FFmpegPresent.currentData() == "balance":
                FFmpegPresent = const.FFmpegPreset.AMD_BALANCE
            elif self.CB_FFmpegPresent.currentData() == "speed":
                FFmpegPresent = const.FFmpegPreset.AMD_SPEED

        if self.CB_Foreward.isChecked():
            FFmpegForeward = int(self.SB_Forward.value())
        else:
            FFmpegForeward = None

        if self.CB_AdjustiveNormalize.isChecked():
            FFmpegSelfAdaptive = int(self.SB_AN.value())
        else:
            FFmpegSelfAdaptive = None
        process_unit_template = {
            "version": const.__version__,
            "file": file,
            "watermark_method": watermark_method,
            "attachment_data": attachment_data,
            "output_name": output_name,
            "output_path": output_path,
            "slice_length": slice_length,
            "sample_times": sample_times,
            "sample_extend": sample_extend,
            "process_limit": multi_process,
            "sample_type": sample_type,
            "manual_sample_sheet": manual_sample_sheet,
            "watermark_content": watermark_content,
            "BitRateControl": bitrate_control,
            "MaximumBitRate": MaximumBitRate,
            "TargetBitRate": TargetBitRate,
            "FFmpegEncoder": FFmpegEncoder,
            "FFmpegTune": FFmpegTune,
            "FFmpegPresent": FFmpegPresent,
            "FFmpegForeward": FFmpegForeward,
            "FFmpegSelfAdaptive": FFmpegSelfAdaptive,
            "output_format": output_format,
            "two_pass": two_pass,
        }
        self.template = process_unit_template

    def set_out_path(self):
        path = QFileDialog.getExistingDirectory(self, "选择输出目录")
        if path:
            self.LE_VideoExportPath.setText(path)

    def set_text(self):
        self.L_CreateProject.setText(_("创建新项目"))
        for device in list(self.render_device.keys()):
            self.CB_RenderDevices.addItem(device)
        self.CB_BitRateControl.addItem(_("VBR"))
        self.CB_BitRateControl.addItem(_("CBR"))
        self.CB_VideoExportFormat.addItem(_("MP4"))
        self.CB_VideoExportFormat.addItem(_("MKV"))
        self.CB_VideoExportFormat.addItem(_("MOV"))
        self.CB_EncodePattern.addItem(_("单次编码"))
        self.CB_EncodePattern.addItem(_("二次编码(全分辨率)"))
        self.CB_WatermarkAgori.addItems(
            [_("GuoFei"), _("FireKeeper"), _("ShieldMint_DCT"), _("ShieldMint_RivaGan")]
        )
        self.CB_Sampler.addItems([_("随机采样器"), _("平均采样器"), _("固定值"), _("全部采样")])

    def set_connections(self):
        self.CB_RenderDevices.currentIndexChanged.connect(self.set_encoders)
        self.CB_VideoEncoder.currentIndexChanged.connect(self.DXV_OPT)
        self.CB_BitRateControl.currentIndexChanged.connect(self.bitrate_control_changed)
        self.CB_VideoEncoder.currentIndexChanged.connect(self.set_encoder_options)
        self.HS_FrameExtend.valueChanged.connect(self.sync_frame_set_HS)
        self.SB_FrameExtend.valueChanged.connect(self.sync_frame_set_SB)
        self.CB_Sampler.currentIndexChanged.connect(self.sample_set)
        self.CB_WatermarkAgori.currentIndexChanged.connect(self.set_watermark_params)

    def sync_frame_set_HS(self):
        self.SB_FrameExtend.setValue(int(self.HS_FrameExtend.value()))

    def sync_frame_set_SB(self):
        self.HS_FrameExtend.setValue(int(self.SB_FrameExtend.value()))

    def initial_CB(self):
        self.set_encoders()

    def check_validity(self, for_preset=False):
        # 1. 水印内容基本检查
        wm_text = self.LE_WatermarkContent.text().strip()
        if not for_preset and len(wm_text) == 0:
            showFlyout(
                self,
                self.LE_WatermarkContent,
                InfoBarIcon.ERROR,
                _("请输入水印内容！"),
                _("水印内容不能为空！"),
            )
            return False

        if not for_preset and len(wm_text) >= 500:
            showFlyout(
                self,
                self.LE_WatermarkContent,
                InfoBarIcon.ERROR,
                _("其实这个并不是很能藏的......"),
                _("水印长度过长！"),
            )
            return False

        # 2. 图片水印路径检查 (修正报错点)
        if not for_preset and self.CB_WatermarkAgori.currentIndex() in (0,1) and self.CB_IW.isChecked():
            img = read_image(wm_text)
            # 必须使用 'is None' 显式判断，严禁直接使用 'if not read_image(...):'
            if img is None:
                showFlyout(self, self.LE_WatermarkContent, InfoBarIcon.ERROR,
                           _("请检查图片路径是否正确？是否为有权限目录？"), _("图片无法读取！"))
                return False

        # 3. 比特率校验逻辑优化 (合并了非空、长度和格式校验)
        idx = self.CB_BitRateControl.currentIndex()
        br_raw = self.LE_BitRate.text().strip()
        mbr_raw = self.LE_MaxBitRate.text().strip()

        def is_invalid_br(text):
            from modules.GenerateVideo import rate_bits
            try:
                rate_bits(text)
                return False
            except ValueError:
                return True

        if idx == 1:  # 固定比特率
            if is_invalid_br(br_raw):
                showFlyout(self, self.CB_BitRateControl, InfoBarIcon.ERROR, _("请重新输入比特率！"),
                           _("比特率不合规或为空！"))
                return False
        else:  # 动态比特率
            if is_invalid_br(br_raw) or is_invalid_br(mbr_raw):
                showFlyout(self, self.CB_BitRateControl, InfoBarIcon.ERROR, _("请重新输入比特率！"),
                           _("比特率不合规或为空！"))
                return False

        if idx == 0 and media.rate_bits(mbr_raw) < media.rate_bits(br_raw):
            showFlyout(self, self.LE_MaxBitRate, InfoBarIcon.ERROR, _("最大码率不能低于目标码率"), "")
            return False

        # 4. 算法与编码器逻辑检查
        # RivaGan 长度检查
        if self.CB_WatermarkAgori.currentIndex() == 3:
            if not for_preset and len(wm_text.encode('utf-8')) != 4:
                showFlyout(self, self.LE_WatermarkContent, InfoBarIcon.ERROR,
                           _("RivaGan算法目前并不支持四字节以外长度！"), _("水印长度不匹配！"))
                return False

        # 修正：AV1 与 MOV 兼容性检查 (注意：原代码 self.CB_VideoExportFormat 缺少 .text() 或 .currentText())
        if "AV1" in self.CB_VideoEncoder.text() and self.CB_VideoExportFormat.currentText() == "MOV":
            showFlyout(self, self.CB_VideoEncoder, InfoBarIcon.ERROR, _("AV1编码不支持MOV格式！"),
                       _("请选择其他格式进行编码"))
            return False

        # 5. 采样器与路径检查
        if self.CB_Sampler.currentIndex() == 2 and not self.LE_SamplerSheet.text().strip():
            showFlyout(self, self.CB_Sampler, InfoBarIcon.ERROR, _("请输入采样器工作表"), _("采样表不能为空！"))
            return False

        if self.CB_Sampler.currentIndex() in [0, 1] and self.SB_SamplerTimes.value() == 0:
            showFlyout(self, self.SB_SamplerTimes, InfoBarIcon.ERROR, _("请输入采样次数！"), _("采样次数不能为0！"))
            return False

        if self.SB_Slicelength.value() == 0:
            showFlyout(self, self.SB_Slicelength, InfoBarIcon.ERROR, _("请输入切片长度！"), _("切片长度不能为0！"))
            return False

        if not for_preset and not self.LE_VideoExportPath.text().strip():
            showFlyout(self, self.LE_VideoExportPath, InfoBarIcon.ERROR, _("请输入导出路径！"), _("导出路径不能为空！"))
            return False

        # 6. 动态参数校验 (参数1-4)
        for i, le in enumerate([self.LE_wmpara1, self.LE_wmpara2, self.LE_wmpara3, self.LE_wmpara4], 1):
            if le.isVisible():
                val = le.text().strip()
                if not val:
                    showFlyout(self, le, InfoBarIcon.ERROR, _(f"请输入参数{i}！"), _(f"参数{i}不能为空！"))
                    return False
                try:
                    self.bounds(le)
                except ValueError:
                    showFlyout(self, le, InfoBarIcon.ERROR, _(f"请输入参数{i}！"), _(f"参数{i}不合规！"))
                    return False

        return True



    def set_watermark_params(self):
        current_wm_method = self.CB_WatermarkAgori.currentText()
        self.L_wmpara1.show()
        self.LE_wmpara1.show()
        self.L_wmpara2.show()
        self.LE_wmpara2.show()
        self.L_wmpara3.show()
        self.LE_wmpara3.show()
        self.L_wmpara4.show()
        self.LE_wmpara4.show()
        self.CB_IW.show()
        if current_wm_method == _("GuoFei"):
            self.L_wmpara1.setText(_("图片密码"))
            self.LE_wmpara1.setPlaceholderText(_("输入数字或范围，例如 100,999"))
            self.L_wmpara2.setText(_("水印密码"))
            self.LE_wmpara2.setPlaceholderText(_("输入数字或范围，例如 100,999"))
            self.L_wmpara3.hide()
            self.LE_wmpara3.hide()
            self.L_wmpara4.hide()
            self.LE_wmpara4.hide()
            self.CB_IW.setEnabled(True)
        elif current_wm_method == _("FireKeeper"):
            self.L_wmpara1.setText(_("种子1"))
            self.LE_wmpara1.setPlaceholderText(_("输入数字或范围，例如 100,999"))
            self.L_wmpara2.setText(_("种子2"))
            self.LE_wmpara2.setPlaceholderText(_("输入数字或范围，例如 100,999"))
            self.L_wmpara3.setText(_("除数1"))
            self.LE_wmpara3.setPlaceholderText(_("除数越大鲁棒性越强，但图片失真越严重。输入数字或范围，例如 100,999"))
            self.L_wmpara4.setText(_("除数2"))
            self.LE_wmpara4.setPlaceholderText(_("除数越大鲁棒性越强，但图片失真越严重。输入数字或范围，例如 100,999"))
            self.CB_IW.setEnabled(True)
            self.CB_IW.setChecked(True)
            self.CB_IW.setEnabled(False)
        elif "DCT" in current_wm_method or "RivaGan" in current_wm_method:
            self.CB_IW.setChecked(False)
            self.CB_IW.setEnabled(False)
            self.CB_IW.hide()
            self.L_wmpara1.hide()
            self.LE_wmpara1.hide()
            self.L_wmpara2.hide()
            self.LE_wmpara2.hide()
            self.L_wmpara3.hide()
            self.LE_wmpara3.hide()
            self.L_wmpara4.hide()
            self.LE_wmpara4.hide()
            pass


    def sample_set(self):
        current_sampler = self.CB_Sampler.currentText()
        self.L_SamplerTimes.show()
        self.SB_SamplerTimes.show()
        self.LE_SamplerSheet.show()
        self.L_SamplerSheet.show()
        self.L_FrameExtend.show()
        self.HS_FrameExtend.show()
        self.SB_FrameExtend.show()
        if current_sampler == _("固定值"):
            self.LE_SamplerSheet.show()
            self.L_SamplerSheet.show()
            self.L_SamplerTimes.hide()
            self.SB_SamplerTimes.hide()

        elif current_sampler != _("全部采样"):
            self.LE_SamplerSheet.hide()
            self.L_SamplerSheet.hide()
            self.L_SamplerTimes.show()
            self.SB_SamplerTimes.show()
        else:
            self.L_SamplerSheet.hide()
            self.LE_SamplerSheet.hide()
            self.L_SamplerTimes.hide()
            self.SB_SamplerTimes.hide()
            self.L_FrameExtend.hide()
            self.HS_FrameExtend.hide()
            self.SB_FrameExtend.hide()


    @staticmethod
    def encoders(device):
        candidates={
            "cpu":[("x264","libx264"),("Resolume DXV1","dxv")],
            "nvidia":[("Nvidia NVENC H.264","h264_nvenc"),("Nvidia NVENC HEVC","hevc_nvenc"),("Nvidia NVENC AV1","av1_nvenc")],
            "amd":[("AMD HW H.264","h264_amf"),("AMD HW HEVC","hevc_amf")],
        }
        return [text for text,name in candidates.get(device,[]) if media.available(name)]

    def set_encoders(self):
        current_device=self.CB_RenderDevices.currentText()
        self.CB_VideoEncoder.clear()
        self.CB_VideoEncoder.addItems(self.encoders(self.render_device[current_device]))
        self.set_encoder_options()
        self.DXV_OPT()
        self.sample_set()
        self.set_watermark_params()

    def bitrate_control_changed(self):
        current_bitrate_control = self.CB_BitRateControl.currentText()
        if current_bitrate_control == "CBR":
            self.L_MaxBitRate.hide()
            self.LE_MaxBitRate.hide()
        else:
            self.L_MaxBitRate.show()
            self.LE_MaxBitRate.show()

    def DXV_OPT(self):
        current_encoder = self.CB_VideoEncoder.currentText()
        if "DXV" in current_encoder:
            self.CB_VideoExportFormat.setCurrentText("MOV")
            self.CB_VideoExportFormat.setEnabled(False)
            self.F_VideoEncoder.hide()
        else:
            self.CB_VideoExportFormat.setEnabled(True)
            self.F_VideoEncoder.show()
        if "AMD" in current_encoder:
            self.CB_Foreward.hide()
            self.CB_AdjustiveNormalize.hide()
            self.SB_Forward.hide()
            self.SB_AN.hide()
        else:
            self.CB_Foreward.show()
            self.CB_AdjustiveNormalize.show()
            self.SB_Forward.show()
            self.SB_AN.show()
        if not "NVENC" in current_encoder:
            self.L_EncodePattern.hide()
            self.CB_EncodePattern.hide()
        else:
            self.L_EncodePattern.show()
            self.CB_EncodePattern.show()
        self.set_tune_options()

    def set_tune_options(self):
        current_encoder = self.CB_VideoEncoder.currentText()
        if "AMD" in current_encoder:
            self.CB_Tune.hide()
            self.L_Tune.hide()
        else:
            self.CB_Tune.show()
            self.L_Tune.show()
        self.CB_Tune.clear()
        if "H.264" in current_encoder:
            self.CB_Tune.addItem(_("High Quality"))
            self.CB_Tune.addItem(_("Low Latency"))
            self.CB_Tune.addItem(_("Super Low Latency"))
        elif "HEVC" in current_encoder:
            self.CB_Tune.addItem(_("Super High Quality"))
            self.CB_Tune.addItem(_("High Quality"))
            self.CB_Tune.addItem(_("Low Latency"))
            self.CB_Tune.addItem(_("Super Low Latency"))
        elif "AV1" in current_encoder:
            self.CB_Tune.addItem(_("Super High Quality"))
            self.CB_Tune.addItem(_("High Quality"))
            self.CB_Tune.addItem(_("Low Latency"))
            self.CB_Tune.addItem(_("Super Low Latency"))
        elif "x264" in current_encoder:
            self.CB_Tune.addItem(_("FILM"))
            self.CB_Tune.addItem(_("ANIMATION"))
            self.CB_Tune.addItem(_("GRAIN"))
            self.CB_Tune.addItem(_("STILLIMAGE"))
            self.CB_Tune.addItem(_("PSNR"))
            self.CB_Tune.addItem(_("SSIM"))
            self.CB_Tune.addItem(_("ZEROLATENCY"))
            self.CB_Tune.addItem(_("FASTDECODE"))
            self.CB_Tune.addItem(_("None"))




    def set_encoder_options(self):
        current_encoder = self.CB_VideoEncoder.currentText()
        current_bitrate_control = self.CB_BitRateControl.currentText()


        if "AMD" in current_encoder:
            self.CB_FFmpegPresent.clear()
            self.CB_FFmpegPresent.addItem(_("质量"),userData="quality")
            self.CB_FFmpegPresent.addItem(_("均衡"),userData="balance")
            self.CB_FFmpegPresent.addItem(_("速度"),userData="speed")
            self.CB_Tune.hide()

        if "NVENC" in current_encoder:
            self.CB_FFmpegPresent.clear()
            self.CB_FFmpegPresent.addItem(_("P1"))
            self.CB_FFmpegPresent.addItem(_("P2"))
            self.CB_FFmpegPresent.addItem(_("P3"))
            self.CB_FFmpegPresent.addItem(_("P4"))
            self.CB_FFmpegPresent.addItem(_("P5"))
            self.CB_FFmpegPresent.addItem(_("P6"))
            self.CB_FFmpegPresent.addItem(_("P7"))

        if "x264" in current_encoder:
            self.CB_FFmpegPresent.clear()
            self.CB_FFmpegPresent.addItem(_("PLACEBO"))
            self.CB_FFmpegPresent.addItem(_("VERYSLOW"))
            self.CB_FFmpegPresent.addItem(_("SLOWER"))
            self.CB_FFmpegPresent.addItem(_("SLOW"))
            self.CB_FFmpegPresent.addItem(_("MEDIUM"))
            self.CB_FFmpegPresent.addItem(_("FAST"))
            self.CB_FFmpegPresent.addItem(_("FASTER"))
            self.CB_FFmpegPresent.addItem(_("VERYFAST"))
            self.CB_FFmpegPresent.addItem(_("SUPERFAST"))
            self.CB_FFmpegPresent.addItem(_("ULTRAFAST"))
            self.CB_FFmpegPresent.setCurrentIndex(4)







def showFlyout(self,target,icon,content,title):
    Flyout.create(
        icon=icon,
        title=title,
        content=content,
        target=target,
        parent=self,
        isClosable=True
    )


import os


def is_larger_than_1gb(file_path):
    """
    检测文件大小是否大于1GB

    参数:
        file_path (str): 文件路径

    返回:
        bool: 如果文件大小大于1GB返回True，否则返回False
        str: 如果文件不存在或路径错误，返回错误信息
    """
    try:
        # 检查文件是否存在
        if not os.path.exists(file_path):
            return False, f"文件不存在: {file_path}"

        # 检查是否为文件（不是目录）
        if not os.path.isfile(file_path):
            return False, f"路径不是文件: {file_path}"

        # 获取文件大小（字节）
        file_size = os.path.getsize(file_path)

        # 1GB = 1024 * 1024 * 1024 字节
        gb_size = 1024 * 1024 * 1024

        # 返回比较结果
        return file_size > gb_size, f"文件大小: {file_size} 字节 ({file_size / gb_size:.2f} GB)"

    except Exception as e:
        return False, f"检测文件大小时出错: {str(e)}"

def createSuccessInfoBar(self,title,content):
    InfoBar.success(
        title=title,
        content=content,
        orient=Qt.Horizontal,
        isClosable=True,
        position=InfoBarPosition.TOP,
        # position='Custom',   # NOTE: use custom info bar manager
        duration=2000,
        parent=self
    )



class RecoverWindow(QFrame,Ui_Recover_Form):
    def __init__(self, parent=None):
        super().__init__(parent,Qt.Window)
        self.text_result = []
        self.all_images = []
        self.image = None
        self.has_json = None
        self.json_file = None
        self.plk_data = None
        self.watermark_file = None
        self.video_file = None
        self._inst = None
        self.setupUi(self)
        self.set_up()
        from PySide6.QtWidgets import QCheckBox
        self.full_scan = QCheckBox(_("搜索全部视频帧（较慢）"), self.frame)
        self.horizontalLayout_2.addWidget(self.full_scan)
        self.recover_process = None
        self.frame.receive_file.connect(self.check_and_start)
        self.result = None
        self.image_index = 1
        self.pushButton_2.clicked.connect(self.prev_image)
        self.pushButton_3.clicked.connect(self.next_image)
        self.progressBar.setValue(0)
        self.label_8.setScaledContents(True)
        self.label_8.setFixedSize(256,256)
        self.pushButton_4.clicked.connect(self.save_selected_image)
        self.pushButton_5.clicked.connect(self.save_all_image)
        self.pushButton.clicked.connect(self.save_text_to_file)
        self.tabWidget.setTabText(0,_("恢复设置"))
        self.tabWidget.setTabText(1,_("恢复结果"))
        self.soundplayer = AudioPlayer()
        self.soundplayer.load("assets/sound/complete.wav")
        self.pushButton_4.setText(_("保存当前图片"))
        self.pushButton_5.setText(_("保存所有图片"))
        self.setWindowTitle(_("提取水印"))
        self.L_title.setText(_("提取水印"))
        self.label_3.hide()
        self.SB_SliceLength.hide()
        self.label_2.hide()
        self.importHint=QLabel(_("将视频和对应的 .recover.json 一起拖到这里\n图片可直接拖入，使用外部参数时请同时选择同名 JSON"))
        self.importHint.setAlignment(Qt.AlignCenter)
        self.verticalLayout_2.insertWidget(0,self.importHint,1)
        self.browse=PrimaryPushButton(_("选择文件"))
        self.browse.clicked.connect(self.browse_recovery)
        self.verticalLayout_2.insertWidget(1,self.browse,0,Qt.AlignCenter)
        self.verticalLayout_2.setSpacing(18)
        self.resize(690,400)
        self.error_window = []
        self.is_image = False


    def browse_recovery(self):
        files,_filter=QFileDialog.getOpenFileNames(self,_("选择媒体和恢复文件"),"",
            _("媒体及参数 (*.mp4 *.mkv *.mov *.avi *.json *.jpg *.jpeg *.png *.avif *.webp);;所有文件 (*)"))
        if files:
            self.check_and_start(files)

    def show_error_window(self,err,dump_file):
        if len(self.error_window) <= 10:
            self.error_window.append(error_report.ErrorReportDialog(error=err, dump_file=dump_file))
            self.error_window[-1].show()
        else:
            logger.warning("Error window limit reached", tags="main:RecoverWindow:show_error_window")




    def set_up(self):
        self.F_TextResult.hide()
        self.F_ImageResult.hide()
        self.label_5.setText(_("请先启动分析"))
        logger.debug("RecoverWindow initialized", tags="main:recover_init")

    def check_and_start(self, files):
        if self.recover_process and self.recover_process.is_alive():
            return False
        self.progressBar.setValue(0)
        self.F_TextResult.hide()
        self.F_ImageResult.hide()
        self.text_result = []
        self.result = []
        self.image_index = 1
        self.label_5.show()
        videos, recoveries, images, jsons = [], [], [], []

        # 1. 遍历并分类所有输入文件
        for f in files:
            f_path = str(f).lower()
            if f_path.endswith(("mp4", "mkv", "avi", "mov")):
                videos.append(str(f))
            elif (f_path.endswith(".recover.json") or Path(f_path).name == "recover.json"):
                recoveries.append(str(f))
            elif f_path.endswith(("png", "jpg", "jpeg", "avif", "webp")):
                images.append(str(f))
            elif f_path.endswith(".json"):
                jsons.append(str(f))
            else:
                showFlyout(self, self.L_title, InfoBarIcon.ERROR, _("包含不支持的文件格式"), _("错误"))
                return False

        has_video_task = bool(videos or recoveries)
        has_image_task = bool(images or jsons)

        # 规则 5：不能同时处理视频和图片业务
        if has_video_task and has_image_task:
            showFlyout(self, self.L_title, InfoBarIcon.ERROR, _("不能同时处理视频和图片业务，请分开拖入"), _("错误"))
            return False

        if not has_video_task and not has_image_task:
            return False

        # ================= 视频处理逻辑 (单任务) =================
        if has_video_task:
            if len(videos) != 1 or len(recoveries) != 1:
                showFlyout(self, self.L_title, InfoBarIcon.ERROR, _("请确保只输入一个视频和一个对应的*.recover.json 水印文件"),
                           _("错误"))
                return False

            self.video_file = videos[0]
            self.watermark_file = recoveries[0]
            self.is_image = False

            try:
                self.run_recover(self.video_file, self.watermark_file)
            except (ValueError, TypeError, KeyError, OSError) as exc:
                showFlyout(self, self.L_title, InfoBarIcon.ERROR, _("恢复文件无效"), str(exc))
                return False

            self.label_5.setText(_("正在分析中，请稍候"))
            self.frame.hide()
            self.label_2.setText(_("分析中，请稍等"))
            self.label_2.show()
            return True

        # ================= 图片处理逻辑 (支持多图批量) =================
        if has_image_task:
            if len(jsons) > 0 and len(images) == 0:
                showFlyout(self, self.L_title, InfoBarIcon.ERROR, _("请提供与JSON对应的图片文件"), _("错误"))
                return False

            json_dict = {Path(j).stem: j for j in jsons}
            self.valid_image_tasks = []
            try:
                if len(json_dict) != len(jsons):
                    raise ValueError("同名 JSON 无法区分")
                for path in images:
                    sidecar = json_dict.get(Path(path).stem)
                    data = metadata.read(sidecar) if sidecar else metadata.read_image(path)
                    metadata.image_fields(data)
                    self.valid_image_tasks.append(dict(image=path, type="json" if sidecar else "exif", data=data))
            except (OSError, ValueError, TypeError, KeyError) as exc:
                showFlyout(self, self.L_title, InfoBarIcon.ERROR, _("水印信息无效"), str(exc))
                return False

            # 所有图片校验通过，更新 UI 并启动
            self.is_image = True
            self.label_5.setText(_("正在分析图片，请稍候"))
            self.frame.hide()
            self.label_2.setText(_("分析中，请稍等"))
            self.label_2.show()

            self.run_image_recover()
            return True

        return False

    def pre_process_result(self,*args):
        self.plk_data = self._inst.plk_data
        self.process_result(self._inst.result)

    def process_result(self,result):
        self.finish_recovery()
        ind = 1
        self.label_5.hide()
        self.result = result
        if not result:
            self.label_5.show()
            self.label_5.setText(_("未提取到有效水印"))
            self.frame.show()
            return
        if self.plk_data['watermark_method'] == const.WatermarkAlgorithm.IMAGE_GUOFEI or self.plk_data[
            'watermark_method'] == const.WatermarkAlgorithm.IMAGE_FIREKEEPER:
            self.label_7.setText(_(f"分析完成，候选图片有{len(result)}张"))
            self.F_ImageResult.show()
            self.F_TextResult.hide()
            self.L_CurIndex.setText(f"{self.image_index}/{len(self.result)}")
            self.progressBar_2.setValue(0)
            if len(self.result) > 0:
                self.set_correct_image()
        else:
            self.label_6.setText(_(f"分析完成，候选文字{len(result)}组"))
            self.F_TextResult.show()
            self.F_ImageResult.hide()
            st = ""

            for i in result:
                st += _(f"组{ind}\n")
                for ite in i:
                    st += f"{ite}\n"
                ind += 1
            self.textBrowser.setPlainText(st)
        createSuccessInfoBar(self,_("分析完成"),_(f"请查看分析结果"))

        self.soundplayer.play()



    def rec_image_result(self,a):
        self.finish_recovery()
        self.F_ImageResult.hide()
        self.F_TextResult.hide()
        if a:
            ind = 1
            result = a
            self.label_5.hide()
            tex_result = []
            img_result = []
            for i in result:
                if i[0] == const.WatermarkAlgorithm.IMAGE_GUOFEI or i[0] == const.WatermarkAlgorithm.IMAGE_FIREKEEPER:
                    img_result.append(i[1])
                else:
                    tex_result.append(i[1])
            if tex_result:
                self.text_result = tex_result
                self.label_6.setText(_(f"分析完成，候选文字{len(tex_result)}组"))
                self.F_TextResult.show()
                st = ""
                for i in tex_result:
                    st += _(f"组{ind}\n")
                    # Todo: 得加上同样的有意义字符串检查
                    for ite in [i]:
                        st += f"{ite}\n"
                    ind += 1
                self.textBrowser.setPlainText(st)
            if img_result:
                self.label_7.setText(_(f"分析完成，候选图片有{len(img_result)}张"))
                self.result = img_result
                self.F_ImageResult.show()
                self.L_CurIndex.setText(f"{self.image_index}/{len(self.result)}")
                self.progressBar_2.setValue(0)
                if len(self.result) > 0:
                    self.set_correct_image()
            createSuccessInfoBar(self, _("分析完成"), _(f"请查看分析结果"))
            self.soundplayer.play()
        else:
            self.label_5.setText(_("未提取到有效水印"))
            self.frame.show()



    def recover_image(self):
        for ifes in self.all_images:
            pass


    def save_text_to_file(self):
        if self.text_result:
            self._save_text_to_file(str(self.text_result))
        elif self.result:
            self._save_text_to_file(str(self.result))

    def _save_text_to_file(self,context):
        path = QFileDialog.getSaveFileName(self,_("保存文件"),f"recover_{self.image_index}.txt",_("文本文件 (*.txt)"))[0]
        if path:
            with open(path,"w",encoding="utf-8") as f:
                f.write(context)

    def save_selected_image(self):
        if self.result:
            path = QFileDialog.getSaveFileName(self,_("保存文件"),f"recover_{self.image_index}.png",_("图像文件 (*.png)"))[0]
            if path:
                write_image(path, self.result[self.image_index-1])

    def save_all_image(self):
        if self.result:
            path = QFileDialog.getSaveFileName(self,_("保存文件"),f"recover_{self.image_index}.png",_("图像文件 (*.png)"))[0]
            if path:
                target = Path(path)
                for i, image in enumerate(self.result):
                    write_image(target.with_name(f"{target.stem}_{i}.png"), image)

    def set_correct_image(self):
        if self.image_index <= len(self.result):
            cur_img = self.result[self.image_index-1]
            pixels = np.clip(cur_img, 0, 255).astype(np.uint8)
            self.label_8.setImage(cv2_to_qpixmap(pixels))

    def next_image(self):
        if 0 < self.image_index < len(self.result):
            self.image_index += 1
            self.set_correct_image()
            self.L_CurIndex.setText(f"{self.image_index}/{len(self.result)}")
            self.progressBar_2.setValue(self.image_index*100//len(self.result))

    def prev_image(self):
        if 0 < self.image_index <= len(self.result) and self.image_index != 1:
            self.image_index -= 1
            self.set_correct_image()
            self.L_CurIndex.setText(f"{self.image_index}/{len(self.result)}")
            self.progressBar_2.setValue(self.image_index * 100 // len(self.result))


    def finish_recovery(self):
        self.frame.show()
        self.label_2.hide()
        self.tabWidget.setCurrentIndex(1)

    def warpper_error(self,*args):
        self.finish_recovery()
        self.label_5.setText(_("恢复失败"))
        self.frame.show()
        self.show_error_window(args[0] if isinstance(args[0],list) else [args[0],""],[])




    def run_recover(self,file,recover_file):
        self._inst = ExtracUnit(file,recover_file,int(self.SB_MaxWorker.value()))
        self._inst.update_progress.connect(self.set_progress)
        self._inst.receive_result.connect(self.pre_process_result)
        self._inst.error_occured.connect(self.warpper_error)
        self.recover_process = threading.Thread(target=self._inst.run, args=(self.full_scan.isChecked(),))
        self.recover_process.start()


    def run_image_recover(self):
        self._inst = ImageDecoder(self.valid_image_tasks)
        self._inst.process_percentage.connect(self.set_progress)
        self._inst.process_over.connect(self.rec_image_result)
        self._inst.error_occur.connect(self.warpper_error)
        self.recover_process = threading.Thread(target=self._inst.check_and_run)
        self.recover_process.start()

    def set_progress(self,progress):
        if type(progress) == float:
            self.progressBar.setValue(round(progress*100))


class NonCriticalErrorDetail(QWidget,Ui_NonCriticalError):
    def __init__(self,error,parent=None):
        super().__init__(parent,Qt.Window)
        self.setupUi(self)
        self.setWindowModality(Qt.ApplicationModal)
        self.setWindowTitle(_("啊哈哈...发生非致命性错误"))
        self.label_2.setImage("./assets/image/NCW.png")
        self.label_2.scaledToHeight(64)
        self.label_2.setBorderRadius(8, 8, 8, 8)
        self.pushButton_2.setText(_("忽略"))
        self.pushButton.setText(_("报告错误"))
        self.label.setText(error[0])
        self.textBrowser.setText(error[1])
        self.pushButton_2.clicked.connect(self.close)


class check_update(QWidget, Ui_NewVersion):
    staged = Signal(str)

    def __init__(self, version, change_log, data):
        super().__init__()
        self.setupUi(self)
        self.version = version
        self.label_2.setText(version)
        self.textBrowser.setPlainText(change_log)
        self.pushButton.clicked.connect(self.close)
        self.pushButton_2.clicked.connect(self.ignore_version)
        self.root = Path(sys.argv[0]).resolve().parent
        self.downloader = None
        if data is None or not update_check.can_install(self.root):
            self.pushButton_3.setEnabled(False)
            self.pushButton_3.setToolTip(_("内置安装仅适用于可写目录中的 Windows x64 版本"))
            return
        url, self.digest = data
        target = self.root / "download" / (self.digest[-16:] + ".zip")
        self.downloader = multithread_downloader.MultiThreadDownloader(url, target, self.digest)
        self.downloader.progress_updated.connect(self.progress)
        self.downloader.download_finished.connect(self.downloaded)
        self.staged.connect(self.finished)
        self.pushButton_3.clicked.connect(self.download)
        self.pushButton_3.setEnabled(update_check.can_install(self.root))

    def ignore_version(self):
        data_path("ignore_version.txt").write_text(self.version, encoding="utf-8")
        self.close()

    def download(self):
        if self.downloader is None or not update_check.can_install(self.root):
            return
        self.pushButton_3.setEnabled(False)
        self.downloader.start_download()

    def progress(self, value):
        self.label_2.setText(f"{value:.1f}%")

    def downloaded(self, success, path, message):
        if not success:
            self.finished(_("下载失败：") + message)
            return
        threading.Thread(target=self.install, args=(path,)).start()

    def install(self, path):
        try:
            folder = stage_release(path, self.digest, root=self.root)
        except Exception as exc:
            self.staged.emit(_("更新失败：") + str(exc))
        else:
            self.staged.emit(_("已保留旧版。请从新目录启动 IVW_Omicron.exe：") + str(folder))

    def finished(self, message):
        self.textBrowser.setPlainText(message)
        self.pushButton_3.setEnabled(update_check.can_install(self.root))
