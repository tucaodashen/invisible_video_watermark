from BasicSystem.paths import data_path
import concurrent.futures as futures
from collections import deque
from contextlib import nullcontext
from enum import Enum
import json
import multiprocessing
import os
from pathlib import Path
import tempfile
import threading
import time
import traceback
from BasicSystem.log_client import get_logger
import uuid

from PySide6.QtCore import Signal, QObject

from BasicSystem import const
from modules import GenerateVideo, PyAv, VideoProcessor, metadata, outputs, packup
from modules.Slice import stamp_frame


class State(Enum):
    WAITING = "等待中"
    QUEUED = "排队中"
    RUNNING = "运行中"
    PAUSED = "已暂停"
    STOPPED = "已终止"
    COMPLETE = "已完成"
    FAILED = "错误"


class ProcessUnit(QObject):
    preview = Signal(str, object)
    update_progress = Signal(float, str, str)
    OccurError = Signal(list, str, list)

    def __init__(self, file, image=False):
        super().__init__()
        self.file = str(file)
        # Some containers (e.g. MKV) require a full decode to count frames.
        # Defer that work until the queue worker starts.
        self.frame_count = 0 if image else None
        self.base_file_name = Path(file).stem
        self.progress_identify = str(uuid.uuid4())
        self.index = None
        self.progress = 0
        self.start_time = self.consumed_timer = None
        self.preference_args = {}
        if data_path("setting.json").is_file():
            self.preference_args = json.loads(data_path("setting.json").read_text(encoding="utf-8"))
        self.output_path = "./"
        self.output_format = "mov"
        self.output_name = "embedded"
        self.watermark_method = self.watermark_content = None
        self.attachment_data = {}
        self.sample_type = const.SamplerType.RANDOM
        self.sample_times = 10
        self.sample_extend = 16
        self.manual_sample_sheet = ""
        self.process_limit = 1
        self.slice_length = 300
        self.FFmpegEncoder = const.Encoder.X264
        self.FFmpegPresent = self.FFmpegTune = None
        self.FFmpegSelfAdaptive = self.FFmpegForeward = None
        self.BitRateControl = const.BitRateControl.CBR
        self.TargetBitRate = "4M"
        self.MaximumBitRate = "8M"
        self.two_pass = False
        self.state = State.WAITING
        self._condition = threading.Condition()
        self._started = False
        self._actual = []
        self._attachments = []
        self.saved_files = []
        self.failure = None

    @property
    def running(self):
        return self.state in (State.QUEUED, State.RUNNING)

    @property
    def completed(self):
        return self.state is State.COMPLETE

    @property
    def paused(self):
        return self.state is State.PAUSED

    @property
    def stopped(self):
        return self.state is State.STOPPED

    @property
    def error_occured(self):
        return self.state is State.FAILED

    @property
    def status(self):
        return 0 if self.error_occured or self.stopped else 1

    @property
    def statue(self):
        return self.state.value

    def set_args(self, **kwargs):
        for key, value in kwargs.items():
            if key == "version":
                if value not in const.COMPATIBLE_VERSIONS:
                    raise ValueError("版本号不匹配")
            elif key == "running":
                if value:
                    self.enqueue()
            elif key in const.process_unit_template or key in ("progress_identify", "dump_uuid"):
                if key == "file" and str(value) != self.file:
                    raise ValueError("输入文件不匹配")
                setattr(self, key, value)
            else:
                raise ValueError("未知任务参数")

    def enqueue(self):
        with self._condition:
            if self.state is not State.WAITING:
                return False
            self.state = State.QUEUED
            return True

    def stop(self):
        with self._condition:
            if self.state in (State.RUNNING, State.PAUSED, State.QUEUED, State.WAITING):
                self.state = State.STOPPED
                self._condition.notify_all()

    def suspend(self):
        with self._condition:
            if self.running:
                self.state = State.PAUSED

    def resume(self):
        with self._condition:
            if self.paused:
                self.state = State.RUNNING if self._started else State.QUEUED
                self._condition.notify_all()

    def checkpoint(self):
        with self._condition:
            self._condition.wait_for(lambda: not self.paused)
            if self.stopped:
                raise futures.CancelledError()

    def process_attachment(self):
        return list(self._attachments)

    def _processed_frames(self, selected, pool):
        # Bound in-flight frames even for full sampling of a long high-resolution source.
        pending = deque()
        last_preview = float("-inf")
        completed = 0
        full = isinstance(selected, range)

        def consume():
            nonlocal last_preview, completed
            index, timestamp, pixels, job = pending.popleft()
            self.checkpoint()
            if job is not None:
                pixels, params = job.result() if pool else job
                self.checkpoint()
                if full:
                    if index != completed:
                        raise ValueError("采样顺序异常")
                    completed += 1
                else:
                    self._actual.append(index)
                if params not in self._attachments:
                    self._attachments.append(params)
            now = time.monotonic()
            self.progress = (index + 1) / self.frame_count * 0.95
            if now - last_preview >= 0.25 or index + 1 == self.frame_count:
                import cv2

                preview = pixels if hasattr(pixels, "shape") else PyAv.pixels_of(pixels)
                scale = min(640 / preview.shape[1], 360 / preview.shape[0], 1)
                self.preview.emit(self.progress_identify, cv2.resize(preview, None, fx=scale, fy=scale))
                last_preview = now
                self.update_progress.emit(self.progress, "", self.progress_identify)
            return timestamp, pixels

        for index, timestamp, pixels in PyAv.frames(self.file, marked=selected):
            self.checkpoint()
            job = None
            if index in selected:
                args = (self.watermark_method, self.attachment_data, pixels, self.watermark_content)
                job = pool.submit(stamp_frame, *args) if pool else stamp_frame(*args)
            pending.append((index, timestamp, pixels if job is None else None, job))
            if len(pending) >= min(self.slice_length, self.process_limit * 2, 32):
                yield consume()
        while pending:
            yield consume()
        if full and completed != self.frame_count:
            raise ValueError("实际水印帧数与采样计划不符")

    def _execute(self):
        metadata.integer(self.process_limit, 1, 61)
        metadata.integer(self.slice_length, 1)
        if self.output_format not in ("mp4", "mov", "mkv"):
            raise ValueError("输出格式无效")
        if self.frame_count is None:
            self.frame_count = VideoProcessor.get_frame_count(self.file, checkpoint=self.checkpoint)
        points = VideoProcessor.sample_indices(
            self.frame_count,
            self.sample_times,
            self.sample_extend,
            self.sample_type,
            self.manual_sample_sheet,
        )
        options = GenerateVideo.encoder_options(
            self.FFmpegEncoder,
            self.BitRateControl,
            self.MaximumBitRate,
            self.TargetBitRate,
            self.FFmpegTune,
            self.FFmpegPresent,
            self.FFmpegForeward,
            self.FFmpegSelfAdaptive,
            self.two_pass,
        )
        root = Path(self.output_path).resolve()
        names = [f"{self.output_name}.{self.output_format}", f"{self.output_name}.recover.json"]
        zipped = self.preference_args.get("OutputStructure", "dir") != "dir"
        for name in [self.output_name + ".zip"] if zipped else names:
            if os.path.lexists(outputs.destination(root, name)):
                raise FileExistsError("输出已存在，请选择新目录")
        with tempfile.TemporaryDirectory(dir=root, prefix=".ivw-") as tmp:
            video, sidecar = [outputs.destination(tmp, name) for name in names]
            workers = VideoProcessor.worker_count(
                min(self.process_limit, self.slice_length), len(points), self.watermark_method
            )
            with (
                futures.ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"))
                if workers > 1
                else nullcontext()
            ) as pool:
                frames = self._processed_frames(
                    points if isinstance(points, range) else set(points), pool
                )
                GenerateVideo.encode_frames(
                    self.file, video, frames, options, self.frame_count, self.checkpoint
                )
            if isinstance(points, range):
                # encode_frames already verified the decoded and encoded frame counts.
                self._actual = list(points)
            elif not self._actual or self._actual != points:
                raise ValueError("实际水印帧与采样计划不符")
            self.checkpoint()
            data = dict(
                version=const.__version__,
                sample_list=self._actual,
                watermark_method=self.watermark_method.value,
                attachment_data=self.process_attachment(),
            )
            metadata.recovery(data, self.frame_count)
            metadata.write(sidecar, data)
            files = [video, sidecar]
            if zipped:
                files = [Path(packup.pack_files_to_zip(files, tmp, self.output_name + ".zip"))]
            with self._condition:
                self.checkpoint()
                self.saved_files = outputs.publish(files, root)
                self.state = State.COMPLETE

    def run(self):
        with self._condition:
            if self._started or self.state not in (State.WAITING, State.QUEUED, State.PAUSED):
                return False
            self._started = True
            if not self.paused:
                self.state = State.RUNNING
        self.consumed_timer = time.time()
        self.start_time = time.strftime("%Y-%m-%d %H:%M:%S")
        log = get_logger(f"ProcessUnit:ProcessUnit:{Path(self.file).name}")
        log.info("开始处理")
        try:
            self.checkpoint()
            self._execute()
            self.progress = 1
            log.success("嵌入完成")
            self.update_progress.emit(1, "", self.progress_identify)
            return True
        except futures.CancelledError:
            log.info("任务取消")
            self.stop()
            return False
        except Exception as exc:
            with self._condition:
                if self.stopped:
                    return False
                self.failure = str(exc)
                self.state = State.FAILED
            log.error(type(exc).__name__)
            self.OccurError.emit([str(exc), traceback.format_exc()], self.progress_identify, [])
            return False
        finally:
            self.final_duration = time.time() - self.consumed_timer
