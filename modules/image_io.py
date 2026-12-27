"""Use Python filesystem APIs for Unicode paths, including Windows."""

from pathlib import Path

import cv2
import numpy as np


def read_image(filename):
    try:
        data = Path(filename).read_bytes()
    except OSError:
        return None
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None


def write_image(filename, img):
    path = Path(filename)
    success, data = cv2.imencode(path.suffix, img)
    if not success:
        raise OSError(f"无法编码图像 {path.name}")
    path.write_bytes(data)
