"""In-process media inspection, encoding, interleaving and verification."""

from contextlib import suppress, nullcontext
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import re

import av

from BasicSystem.const import Encoder, BitRateControl, FFmpegTune

CLOCK = Fraction(1, 90000)
CODECS = {
    Encoder.X264: "libx264",
    Encoder.Resolume_DXV: "dxv",
    Encoder.NVIDIA_H264: "h264_nvenc",
    Encoder.NVIDIA_HEVC: "hevc_nvenc",
    Encoder.NVIDIA_AV1: "av1_nvenc",
    Encoder.AMD_H264: "h264_amf",
    Encoder.AMD_HEVC: "hevc_amf",
}


@dataclass(frozen=True)
class Encoding:
    codec: str
    bit_rate: int | None
    options: dict[str, str]


def available(codec):
    try:
        return av.Codec(codec, "w").is_encoder
    except av.codec.codec.UnknownCodecError:
        return False


def rate_bits(value):
    match = re.fullmatch(r"([0-9]+)([kKmM]?)", str(value).strip())
    if not match or int(match[1]) <= 0:
        raise ValueError("码率必须为正整数，可带 K 或 M")
    return int(match[1]) * {"": 1, "K": 1000, "M": 1000000}[match[2].upper()]


def encoder_options(
    video_encoder,
    bitrate_control,
    maximum_bitrate,
    target_bitrate,
    tune,
    preset,
    fc=None,
    psy=None,
    two_pass=False,
):
    codec = CODECS[video_encoder]
    if video_encoder == Encoder.Resolume_DXV:
        return Encoding(codec, None, {})
    nv = video_encoder.name.startswith("NVIDIA")
    amd = video_encoder.name.startswith("AMD")
    opts = {}
    target = None
    if bitrate_control in (BitRateControl.CBR, BitRateControl.VBR):
        target = rate_bits(target_bitrate)
        fixed = bitrate_control == BitRateControl.CBR
        if nv or amd:
            opts["rc"] = "cbr" if fixed else ("vbr_peak" if amd else "vbr")
        if not fixed or not (nv or amd):
            maximum = target if fixed else rate_bits(maximum_bitrate)
            if maximum < target:
                raise ValueError("最大码率低于目标码率")
            opts.update(maxrate=str(maximum), bufsize=str(maximum * 2))
        if not fixed and nv and two_pass:
            opts["multipass"] = "fullres"
    elif bitrate_control == BitRateControl.CQP and not amd:
        opts["cq" if nv else "crf"] = str(int(target_bitrate))
    else:
        raise ValueError("不支持的码率控制")
    if preset is not None:
        if preset.name.split("_")[0] != video_encoder.name.split("_")[0]:
            raise ValueError("预设与编码器不匹配")
        profile = preset.name.split("_", 1)[1].lower()
        opts["quality" if amd else "preset"] = "balanced" if profile == "balance" else profile
    if not amd:
        if psy is not None:
            opts["spatial-aq" if nv else "aq-mode"] = "1"
            opts["aq-strength"] = str(psy)
        if fc is not None:
            opts["rc-lookahead"] = str(fc)
        if tune not in (None, FFmpegTune.NULL):
            if nv and tune.name.startswith("NV_"):
                opts["tune"] = {"SHQ": "uhq", "HQ": "hq", "LL": "ll", "SLL": "ull"}[
                    tune.name.split("_")[-1]
                ]
            elif not nv and tune.name.startswith("X264_"):
                opts["tune"] = tune.name[5:].lower().replace("zerolantency", "zerolatency")
            else:
                raise ValueError("调优参数与编码器不匹配")
    return Encoding(codec, target, opts)


def probe(path, count=False, checkpoint=None):
    info = {"streams": [], "format": {}}
    with (nullcontext(path) if isinstance(path, av.container.InputContainer) else av.open(str(path))) as media:
        if media.duration is not None:
            info["format"]["duration"] = media.duration / av.time_base
        for stream in media.streams:
            if stream.type not in ("video", "audio"):
                continue
            ctx = stream.codec_context
            entry = dict(index=stream.index, codec_type=stream.type, codec_name=ctx.name)
            if stream.duration is not None:
                entry["duration"] = float(stream.duration * stream.time_base)
            if stream.type == "video":
                entry.update(
                    width=ctx.width,
                    height=ctx.height,
                    avg_frame_rate=str(stream.average_rate or 0),
                    r_frame_rate=str(stream.guessed_rate or 0),
                    nb_frames=stream.frames,
                )
            else:
                entry.update(channels=ctx.channels, sample_rate=ctx.sample_rate)
            info["streams"].append(entry)
        if count:
            video = streams(info, "video")
            if video:
                total = 0
                for _ in media.decode(video=0):
                    if checkpoint:
                        checkpoint()
                    total += 1
                video[0]["nb_read_frames"] = total
    return info


def streams(info, kind):
    return [s for s in info["streams"] if s["codec_type"] == kind]


def frame_rate(stream):
    for key in ("avg_frame_rate", "r_frame_rate"):
        with suppress(ValueError, ZeroDivisionError):
            fps = Fraction(stream.get(key) or "0")
            if fps > 0:
                return fps
    return Fraction(25)


def verify_output(path, original, expected, checkpoint=None):
    info = probe(path, True, checkpoint)
    video = streams(info, "video")
    if len(video) != 1 or video[0]["nb_read_frames"] != expected:
        raise ValueError("输出帧数或视频轨道错误")
    audio = streams(info, "audio")
    if len(audio) != len(streams(original, "audio")):
        raise ValueError("音轨数不匹配")
    source = streams(original, "video")[0]
    tolerance = max(0.05, 1 / float(frame_rate(source)))
    for before, after in [
        (original["format"], info["format"]),
        (source, video[0]),
        *zip(streams(original, "audio"), audio),
    ]:
        if (
            "duration" in before
            and "duration" in after
            and abs(before["duration"] - after["duration"]) > tolerance
        ):
            raise ValueError("输出媒体时长不匹配")


def _audio_tracks(source, output, suffix):
    tracks = {}
    for stream in source.streams.audio:
        # Copy compressed packets when compatible, otherwise transcode to AAC.
        transcode = suffix != ".mkv" and stream.codec_context.name != "aac"
        if transcode:
            ctx = stream.codec_context
            rate = ctx.sample_rate if ctx.sample_rate in av.Codec("aac", "w").audio_rates else 48000
            dst = output.add_stream("aac", rate=rate)
            dst.layout = {1: "mono", 2: "stereo"}.get(ctx.channels, ctx.layout.name)
        else:
            dst = output.add_stream_from_template(stream)
            dst.codec_context.codec_tag = "\0" * 4
        dst.metadata.update(stream.metadata)
        tracks[stream.index] = dst, transcode
    return tracks


def _audio_packets(source, tracks, origin, checkpoint):
    if not tracks:
        return
    for packet in source.demux(*source.streams.audio):
        checkpoint()
        dst, transcode = tracks[packet.stream.index]
        if transcode:
            for frame in packet.decode():
                if frame.pts is not None:
                    frame.pts -= round(origin / frame.time_base)
                yield from dst.encode(frame)
        elif packet.dts is not None:
            offset = round(origin / packet.time_base)
            packet.dts -= offset
            if packet.pts is not None:
                packet.pts -= offset
            packet.stream = dst
            yield packet
    for dst, transcode in tracks.values():
        if transcode:
            yield from dst.encode(None)


def _interleave(output, video_packets, audio_packets):
    # Hold at most one ready packet per iterator, even on long inputs.
    audio = next(audio_packets, None)
    for video in video_packets:
        while audio is not None and audio.dts * audio.time_base <= video.dts * video.time_base:
            output.mux(audio)
            audio = next(audio_packets, None)
        output.mux(video)
    if audio is not None:
        output.mux(audio)
    output.mux(audio_packets)


def _video_packets(stream, frames, origin, expected, end):
    durations = {}
    count = 0
    previous = None

    def emit(frame):
        for packet in stream.encode(frame):
            if packet.pts in durations:
                packet.duration = durations.pop(packet.pts)
            yield packet

    for timestamp, pixels in frames:
        pts = round((timestamp - origin) / CLOCK)
        if previous is not None:
            if pts <= previous.pts:
                raise ValueError("视频时间戳未递增")
            durations[previous.pts] = pts - previous.pts
            yield from emit(previous)
        if isinstance(pixels, av.VideoFrame):
            previous = pixels
            previous.pict_type = 0
        else:
            previous = av.VideoFrame.from_ndarray(pixels, format="bgr24")
        previous.time_base = CLOCK
        previous.pts = pts
        count += 1
    if count != expected or not count:
        raise ValueError("输入视频解码不完整")
    if end is not None and end > previous.pts:
        durations[previous.pts] = end - previous.pts
    yield from emit(previous)
    yield from emit(None)


def encode_frames(source, path, frames, options, expected, checkpoint):
    from itertools import chain

    info = probe(source)
    fps = frame_rate(streams(info, "video")[0])
    if not available(options.codec):
        raise ValueError(f"当前 PyAV 不含 {options.codec} 编码器，请切换为 CPU / x264")
    first = next(frames, None)
    if first is None:
        raise ValueError("没有可编码的视频帧")
    with av.open(str(source)) as media, av.open(str(path), "w") as output:
        origin = Fraction(media.start_time, av.time_base) if media.start_time is not None else first[0]
        original = media.streams.video[0]
        video = output.add_stream(options.codec, rate=fps)
        if isinstance(first[1], av.VideoFrame):
            video.height, video.width = first[1].height, first[1].width
        else:
            video.height, video.width = first[1].shape[:2]
        odd = video.width % 2 or video.height % 2
        video.pix_fmt = (
            "rgba"
            if options.codec == "dxv"
            else ("yuv444p" if odd or options.codec == "libx264" else "yuv420p")
        )
        video.time_base = video.codec_context.time_base = CLOCK
        if options.bit_rate:
            video.bit_rate = options.bit_rate
        video.options = options.options.copy()
        tracks = _audio_tracks(media, output, path.suffix)
        output.start_encoding()
        end = None
        video_origin = origin
        if media.format.name == "avi" and original.start_time is not None:
            # AVI can synthesize shifted PTS for reordered codecs. Anchor the
            # first picture to the stream start and keep inter-frame spacing.
            video_origin += first[0] - original.start_time * original.time_base
        if original.duration is not None:
            end = round((first[0] - video_origin + original.duration * original.time_base) / CLOCK)
        packets = _video_packets(video, chain([first], frames), video_origin, expected, end)
        _interleave(output, packets, _audio_packets(media, tracks, origin, checkpoint))
    verify_output(path, info, expected, checkpoint)


def add_audio_to_video(video_path, audio_path, output_path):
    """Copy the original compressed video and add the supplied audio without a subprocess."""
    path = Path(output_path)
    with av.open(str(video_path)) as video, av.open(str(audio_path)) as audio:
        if not video.streams.video or not audio.streams.audio:
            raise ValueError("缺少视频或音频轨道")
        with path.open("xb") as file:
            try:
                with av.open(
                    file,
                    "w",
                    format={".mkv": "matroska", ".mov": "mov", ".mp4": "mp4"}[path.suffix.lower()],
                ) as output:
                    dst = output.add_stream_from_template(video.streams.video[0])
                    tracks = _audio_tracks(audio, output, path.suffix.lower())

                    def packets():
                        for packet in video.demux(video=0):
                            if packet.dts is not None:
                                packet.stream = dst
                                yield packet

                    _interleave(output, packets(), _audio_packets(audio, tracks, 0, lambda: None))
            except BaseException:
                file.close()
                path.unlink(missing_ok=True)
                raise


def duration(path):
    info = probe(path)
    return info["format"].get("duration") or streams(info, "video")[0].get("duration", 0)
