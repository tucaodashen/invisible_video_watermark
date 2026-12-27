import threading
import cv2
import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, Signal
from modules import metadata
from modules.ExtractUnit import decode_frame


class ImageDecoder(QObject):
    process_over = Signal(list)
    error_occur = Signal(str)
    process_percentage = Signal(float)

    def __init__(self, tasks):
        super().__init__()
        self.tasks = tasks
        self._result = []
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def check_and_run(self):
        self._result.clear()
        try:
            for index, task in enumerate(self.tasks, 1):
                if self._stop_event.is_set():
                    return
                data = task.get("data")
                if data is None and task["type"] == "exif":
                    data = metadata.read_image(task["image"])
                method, fields = metadata.image_fields(data)
                with Image.open(task["image"]) as image:
                    frame = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
                self._result.extend([method, x] for x in decode_frame(frame, method, [fields]))
                self.process_percentage.emit(index / len(self.tasks))
            self.process_over.emit(self._result)
        except Exception as exc:
            self.error_occur.emit(str(exc))
