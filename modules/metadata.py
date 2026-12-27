"""Versioned data-only interchange for presets, video recovery and image tags."""

import json
from enum import Enum
from pathlib import Path

from BasicSystem import const
from BasicSystem.const import WatermarkAlgorithm as Algorithm

MAX_BYTES = 32 * 1024 * 1024
ENUMS = dict(
    watermark_method=Algorithm,
    sample_type=const.SamplerType,
    BitRateControl=const.BitRateControl,
    FFmpegEncoder=const.Encoder,
    FFmpegTune=const.FFmpegTune,
    FFmpegPresent=const.FFmpegPreset,
)


def require(condition):
    if not condition:
        raise ValueError("无效或不兼容的水印数据")


def integer(n, low=0, high=2**32 - 1):
    require(type(n) is int and low <= n <= high)
    return n


def read(path):
    path = Path(path)
    require(path.suffix.lower() == ".json")
    with path.open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES)
    try:
        data = json.loads(raw.decode("utf-8"))
    except RecursionError as exc:
        raise ValueError("JSON 嵌套层数过多") from exc
    require(isinstance(data, dict))
    return data


def write(path, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    require(len(raw) <= MAX_BYTES)
    with Path(path).open("xb") as handle:
        handle.write(raw)


def attachment(method, fields, *, preset=False):
    require(isinstance(fields, dict))
    a = dict(fields)
    if method in (Algorithm.TEXT_FREQM, Algorithm.TEXT_RIVAGAN):
        expected = "rivaGan" if method == Algorithm.TEXT_RIVAGAN else "dwtDct"
        require(a.get("wmType") == "bytes" and a.get("method") == expected)
        require(set(a) == ({"wmType", "method"} if preset else {"wmType", "method", "length"}))
        if not preset:
            n = integer(a["length"], 8, 65536)
            require(n % 8 == 0 and (expected != "rivaGan" or n == 32))
    else:
        keys = (
            {"seed1", "seed2", "mod1", "mod2"}
            if method == Algorithm.IMAGE_FIREKEEPER
            else {"img_password", "wm_password"}
        )
        require(set(a) == (keys if preset else keys | {"len_wm"}))
        for key in keys:
            integer(a[key])
        if method == Algorithm.IMAGE_FIREKEEPER:
            require(0 < a["mod1"] and a["mod2"] <= a["mod1"])
        if not preset:
            size = a["len_wm"]
            if method == Algorithm.TEXT_GOUFEI:
                integer(size, 1, 65536)
            else:
                require(isinstance(size, (tuple, list)) and len(size) == 2)
                require(integer(size[0], 1) * integer(size[1], 1) <= 4_194_304)
                a["len_wm"] = tuple(size)
    return a


def check_capacity(method, fields, shape):
    height, width = shape[:2]
    capacity = (height // 8) * (width // 8)
    if method in (Algorithm.IMAGE_GUOFEI, Algorithm.IMAGE_FIREKEEPER):
        rows, cols = fields["len_wm"]
        require(rows * cols <= capacity)
    elif method == Algorithm.TEXT_GOUFEI:
        require(fields["len_wm"] <= capacity)
    elif method == Algorithm.TEXT_FREQM:
        require(fields["length"] <= capacity)


def recovery(data, frames):
    require(
        isinstance(data, dict)
        and set(data) == {"version", "sample_list", "watermark_method", "attachment_data"}
    )
    require(data["version"] in const.COMPATIBLE_VERSIONS)
    method = Algorithm(integer(data["watermark_method"]))
    points = data["sample_list"]
    require(isinstance(points, list) and 0 < len(points) <= frames)
    for index, n in enumerate(points):
        integer(n, 0, frames - 1)
        require(index == 0 or n > points[index - 1])
    attachments = data["attachment_data"]
    require(isinstance(attachments, list) and 1 <= len(attachments) <= 64)
    return dict(
        data, watermark_method=method, attachment_data=[attachment(method, a) for a in attachments]
    )


def preset_path(folder, name):
    require(isinstance(name, str) and bool(name.strip()) and name not in (".", ".."))
    require(not any(c in name for c in "/\\:\x00"))
    return Path(folder) / (name + ".json")


def save_preset(path, template):
    data = {k: v.value if isinstance(v, Enum) else v for k, v in template.items()}
    data.update(file=None, output_path=None, watermark_content=None)
    preset(data)
    write(path, data)


def preset(raw):
    require(set(raw) == set(const.process_unit_template))
    data = dict(raw)
    require(data["version"] == const.__version__)
    for k in ("file", "output_path", "watermark_content"):
        require(data[k] is None)
    for key, enum in ENUMS.items():
        if data[key] is None and key in ("FFmpegTune", "FFmpegPresent"):
            continue
        data[key] = enum(integer(data[key]))
    attachment(data["watermark_method"], data["attachment_data"], preset=True)
    integer(data["process_limit"], 1, 61)
    integer(data["slice_length"], 1)
    integer(data["sample_times"])
    integer(data["sample_extend"])
    for field in ("FFmpegForeward", "FFmpegSelfAdaptive"):
        if data[field] is not None:
            integer(data[field], 0, 1000)
    for field in ("TargetBitRate", "MaximumBitRate", "manual_sample_sheet"):
        require(data[field] is None or isinstance(data[field], str))
    require(data["two_pass"] is None or type(data["two_pass"]) is bool)
    require(data["output_format"] in ("mp4", "mkv", "mov") and data["output_name"] == "embedded")
    return data


def image_data(method, fields):
    return dict(
        version=const.__version__,
        software=const.software_name,
        algorithm=method.value,
        parameters=attachment(method, fields),
    )


def image_fields(data):
    require(isinstance(data, dict) and set(data) == {"version", "software", "algorithm", "parameters"})
    require(
        data["version"] in const.IMAGE_COMPATIBLE_VERSIONS and data["software"] == const.software_name
    )
    method = Algorithm(integer(data["algorithm"]))
    return method, attachment(method, data["parameters"])


def read_image(path):
    from PIL import Image
    import piexif

    with Image.open(path) as image:
        exif = image.getexif()
        raw = exif.get_ifd(piexif.ImageIFD.ExifTag).get(piexif.ExifIFD.UserComment)
    require(isinstance(raw, bytes) and raw.startswith(b"ASCII\0\0\0") and len(raw) < 65536)
    data = json.loads(raw[8:].decode("ascii"))
    image_fields(data)
    return data
