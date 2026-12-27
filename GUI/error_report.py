import os.path

from PySide6.QtWidgets import QFrame,QApplication
from PySide6.QtCore import Signal
from GUI.error import Ui_ErrorReport
from modules.LogProcessor import LogProcessor
import sys

LEVELS = ("debug", "info", "error", "warning", "critical", "success")


class ErrorReportDialog(QFrame,Ui_ErrorReport):
    error_signal = Signal()
    def __init__(self, parent=None,error=None,dump_file=None):
        super().__init__(parent)
        self.setupUi(self)
        self.Image_lab.scaledToHeight(64)
        if error is not None:
            self.L_ErrorType.setText(str(error[0]))
            self.TB_Stack.setText(error[1])
        if dump_file is not None:
            st = ""
            for i in dump_file:
                size = os.path.getsize(os.path.join("./dumps",i))
                if size != 0:
                    st += str(i) + f"({size} bytes)" + "\n"
            self.textBrowser_5.setText(st)
        from BasicSystem.log_client import session_log
        name = session_log()
        self.lp = LogProcessor(name)
        self.comboBox_6.addItems(["ALL", *LEVELS])
        self.comboBox_3.addItems(["ALL", *LEVELS])
        self.comboBox_5.addItems(["ALL", *self.lp.get_all_extract_task()])
        self.comboBox_2.addItems(["ALL", *self.lp.get_all_embed_task()])
        self.comboBox_5.currentIndexChanged.connect(self.get_target_extract_log)
        self.comboBox_6.currentIndexChanged.connect(self.get_target_extract_log)
        self.spinBox_2.valueChanged.connect(self.get_target_extract_log)
        self.pushButton_2.clicked.connect(self.show_error_report)
        self.comboBox_2.currentIndexChanged.connect(self.get_target_process_log)
        self.comboBox_3.currentIndexChanged.connect(self.get_target_process_log)
        self.spinBox.valueChanged.connect(self.get_target_process_log)

        self.textBrowser_2.setPlainText("\n".join(self.lp.output_main_process_logs(LEVELS)))
        self.get_target_extract_log()
        self.get_target_process_log()

    @staticmethod
    def _show_tasks(view, task, level, process, query):
        levels = LEVELS if level.currentIndex() == 0 else [level.currentText()]
        selected = None if task.currentIndex() == 0 else task.currentText()
        view.setPlainText("\n".join(query(selected, levels, process.value())))

    def get_target_extract_log(self):
        self._show_tasks(self.textBrowser_4, self.comboBox_5, self.comboBox_6,
                         self.spinBox_2, self.lp.output_extract_unit_logs)

    def get_target_process_log(self):
        self._show_tasks(self.textBrowser_3, self.comboBox_2, self.comboBox_3,
                         self.spinBox, self.lp.output_process_unit_logs)

    def show_error_report(self):
        self.error_signal.emit()



if __name__ == "__main__":
    app = QApplication(sys.argv)
    dialog = ErrorReportDialog(dump_file=['coredumpy_test.mp4_7_d8247a3a-509e-45eb-bb0d-90c3b7e5ce8b.dump'])
    dialog.show()
    sys.exit(app.exec())