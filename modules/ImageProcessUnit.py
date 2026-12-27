from modules.image_io import read_image
import json
from pathlib import Path
import tempfile
import traceback
import cv2
import piexif
from PIL import Image
from PySide6.QtCore import QObject, Signal
from BasicSystem import const
from modules import metadata, outputs
from modules.Slice import stamp_frame


class ImageProcessUnit(QObject):
    log_emit = Signal(str)
    switch_image = Signal(str)
    error_occur = Signal(dict)
    process_over = Signal()
    stamp = staticmethod(stamp_frame)

    def __init__(
        self,
        image,
        watermark_method,
        attachment_data,
        output_path,
        prefix="",
        ext=const.IMAGE_TYPE.PNG,
        quality=100,
        output_method="exif",
        content="",
    ):
        super().__init__()
        self.image = list(image)
        self.watermark_method = watermark_method
        self.attachment_data = attachment_data
        self.output_path = output_path
        self.name_prefix = prefix
        self.ext = ext
        self.quality = quality
        self.output_method = output_method
        self.content = content
        self.succeeded = []
        self.failed = []

    def _one(self, source):
        if not self.output_path or self.output_method not in ("json", "exif"):
            raise ValueError("无效输出目录或格式")
        root = Path(self.output_path)
        name = self.name_prefix + Path(source).stem
        target = outputs.destination(root, name + self.ext.value)
        if target.exists():
            raise FileExistsError("图片已存在，请更改前缀或输出目录")
        frame = read_image(str(source))
        pixels, fields = self.stamp(self.watermark_method, self.attachment_data, frame, self.content)
        data = metadata.image_data(self.watermark_method, fields)
        image = Image.fromarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB))
        with tempfile.TemporaryDirectory(dir=root, prefix=".ivw-") as temp:
            staged = Path(temp) / target.name
            files = [staged]
            options = {"quality": self.quality}
            if self.output_method == "json":
                sidecar = staged.with_suffix(".json")
                metadata.write(sidecar, data)
                files.append(sidecar)
            else:
                with Image.open(source) as original:
                    raw = original.info.get("exif")
                tags = piexif.load(raw) if raw else {"0th": {}, "Exif": {}}
                tags["0th"][piexif.ImageIFD.Software] = const.software_name.encode("ascii")
                tags["0th"].pop(piexif.ImageIFD.Orientation, None)
                comment = b"ASCII\0\0\0" + json.dumps(data, ensure_ascii=True).encode("ascii")
                tags["Exif"][piexif.ExifIFD.UserComment] = comment
                options["exif"] = piexif.dump(tags)
            image.save(staged, **options)
            with Image.open(staged) as check:
                check.load()
            if self.output_method == "exif":
                metadata.read_image(staged)
            outputs.publish(files, root)
        return target

    def run(self):
        try:
            for source in self.image:
                self.switch_image.emit(str(source))
                try:
                    self.succeeded.append(self._one(source))
                    self.log_emit.emit(f"已写入 {Path(source).name}")
                except Exception as exc:
                    self.failed.append(source)
                    self.log_emit.emit(f"处理失败 {Path(source).name}：{exc}")
                    self.error_occur.emit(
                        dict(
                            error_type=type(exc).__name__,
                            error_message=str(exc),
                            stack_trace=traceback.format_exc(),
                            core_dump=None,
                        )
                    )
            self.log_emit.emit(f"成功 {len(self.succeeded)}，失败 {len(self.failed)}")
            return not self.failed
        finally:
            self.process_over.emit()
