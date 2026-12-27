"""Picklable per-frame job. The parent alone owns the decoder, encoder and output."""

import numpy as np
from BasicSystem.const import WatermarkAlgorithm as Algorithm
from modules import metadata


def stamp_frame(method, params, frame, content):
    from modules import watermarkstamper as wm

    functions = {
        Algorithm.IMAGE_GUOFEI: wm.guofei_image,
        Algorithm.IMAGE_FIREKEEPER: wm.firekeeper_image,
        Algorithm.TEXT_GOUFEI: wm.guofei_text,
        Algorithm.TEXT_FREQM: wm.freqmethod_text,
        Algorithm.TEXT_RIVAGAN: wm.freqmethod_text,
    }
    if frame is None or method not in functions:
        raise ValueError("无效输入或水印算法")
    metadata.attachment(method, params, preset=True)
    height, width = frame.shape[:2]
    capacity = (height // 8) * (width // 8)
    if method in (Algorithm.IMAGE_GUOFEI, Algorithm.IMAGE_FIREKEEPER):
        if not isinstance(content, np.ndarray) or content.shape[0] * content.shape[1] > capacity:
            raise ValueError("图片水印无效或超过容量")
    else:
        if not isinstance(content, str) or not content.strip():
            raise ValueError("水印内容不能为空")
        bits = len(content.encode("utf8")) * 8
        if method == Algorithm.TEXT_RIVAGAN:
            if bits != 32:
                raise ValueError("RivaGAN 仅支持 4 字节")
        elif bits > capacity:
            raise ValueError("文字水印超过容量")
    result, fields = functions[method](frame, content, params)
    if result is None or result.shape != frame.shape:
        raise ValueError("水印算法返回无效图片")
    if result.dtype == np.uint8:
        image = np.ascontiguousarray(result)
    else:
        if not np.isfinite(result).all():
            raise ValueError("水印算法返回无效图片")
        image = np.clip(np.rint(result), 0, 255).astype(np.uint8)
    if np.array_equal(frame, image):
        raise ValueError("水印未改变图像")
    return image, metadata.attachment(method, fields)
