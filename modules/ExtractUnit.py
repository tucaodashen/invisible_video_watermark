"""Recover only the recorded frames, using a bounded queue in display order."""

from collections import deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
import multiprocessing
from pathlib import Path
import traceback
from BasicSystem.log_client import get_logger
import time

import cv2
import numpy as np
from PySide6.QtCore import QObject, Signal

from BasicSystem.const import WatermarkAlgorithm as Algorithm
from modules import metadata, PyAv, VideoProcessor, watermarkdecoder as decoder
from modules.text_postprocess import group_text


def decode_frame(image, method, attachments):
    candidates = []
    for fields in attachments:
        metadata.check_capacity(method, fields, image.shape)
        if method == Algorithm.IMAGE_GUOFEI:
            candidates.append(decoder.guofei_image_decoder(image, fields))
        elif method == Algorithm.IMAGE_FIREKEEPER:
            combined, planes = decoder.firekeeper_image_decoder(image, fields)
            candidates.extend([combined, *planes])
        else:
            try:
                if method == Algorithm.TEXT_FREQM:
                    text, valid = decoder.freqm_text_decoder(image, fields)
                    if not valid:
                        continue
                elif method == Algorithm.TEXT_GOUFEI:
                    text = decoder.goufei_text_decoder(image, fields)
                else:
                    text = decoder.rivagan_text_decoder(image, fields)
            except (UnicodeError, ValueError):
                continue
            if text and text.isprintable() and "�" not in text:
                candidates.append(text)
    return candidates


class ExtracUnit(QObject):
    update_progress = Signal(float)
    receive_result = Signal()
    error_occured = Signal(list)

    def __init__(self, video, recovery_file, max_worker=6):
        super().__init__()
        self.video = video
        self.recovery_file = recovery_file
        self.plk_data = None
        self.max_worker = min(61, max(1, max_worker))
        self.result = []

    def _decode(self, pool, points):
        fields = []
        for entry in self.plk_data["attachment_data"]:
            if entry not in fields:
                fields.append(entry)
        method = self.plk_data["watermark_method"]
        pending = deque()
        for _, _, image in PyAv.frames(self.video, points, ordered=True):
            if pool is None:
                yield decode_frame(image, method, fields)
            else:
                pending.append(pool.submit(decode_frame, image, method, fields))
                if len(pending) >= min(self.max_worker * 2, 32):
                    yield pending.popleft().result()
        while pending:
            yield pending.popleft().result()

    def run(self, full_scan=False):
        log = get_logger(f"ExtractUnit:ExtractUnit:{Path(self.video).name}")
        log.info("开始处理")
        try:
            data = metadata.read(self.recovery_file)
            # Reject malformed sidecars before a potentially expensive AVI/MKV scan.
            self.plk_data = metadata.recovery(data, 2**63 - 1)
            # Missing header counts need no extra scan for sparse recovery.
            # The final result count below also rejects targets past EOF.
            self.frame_count = VideoProcessor.get_frame_count(self.video, allow_scan=full_scan)
            if self.frame_count is not None and self.plk_data["sample_list"][-1] >= self.frame_count:
                raise ValueError("采样帧超出视频范围")
            points = None if full_scan else self.plk_data["sample_list"]
            if points is not None and len(points) == self.frame_count:
                # Metadata already guarantees strict ordering and valid bounds.
                points = None
            total = self.frame_count if points is None else len(points)
            workers = VideoProcessor.worker_count(
                self.max_worker, total, self.plk_data["watermark_method"]
            )
            images, texts = {}, []
            count = 0
            last = float("-inf")
            with (
                ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"))
                if workers > 1
                else nullcontext()
            ) as pool:
                for count, results in enumerate(self._decode(pool, points), 1):
                    for candidate in results:
                        if isinstance(candidate, str):
                            texts.append(candidate)
                        elif len(images) < 256:
                            gray = cv2.resize(candidate, (16, 16), interpolation=cv2.INTER_AREA)
                            key = np.packbits(gray > gray.mean()).tobytes()
                            images.setdefault(key, candidate)
                    now = time.monotonic()
                    if now - last >= 0.25 or count == total:
                        self.update_progress.emit(count / total)
                        last = now
            if count != total:
                raise EOFError("视频未包含全部采样帧")
            self.result = list(images.values()) if images else group_text(texts)
            log.success("提取完成")
            self.receive_result.emit()
            return self.result
        except Exception as exc:
            log.error(type(exc).__name__)
            self.error_occured.emit([str(exc), traceback.format_exc()])
            return None
