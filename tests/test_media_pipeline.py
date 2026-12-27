from pathlib import Path
import subprocess
from fractions import Fraction
import struct
import av
import zipfile
import numpy as np
import pytest

from BasicSystem import const as c
from modules import GenerateVideo as g, VideoProcessor as v, PyAv, metadata, outputs
from modules.ProcessUnit import ProcessUnit, State
from modules.ExtractUnit import ExtracUnit, decode_frame
from modules import watermarkdecoder
from modules.text_postprocess import group_text
from modules.packup import pack_files_to_zip


def make_video(path, n=10, audio=0, variable=False, audio_codec="aac"):
    graph = av.filter.Graph()
    src = graph.add("testsrc2", "size=320x256:rate=10")
    sink = graph.add("buffersink")
    src.link_to(sink)
    graph.configure()
    with av.open(str(path), "w") as media:
        stream = media.add_stream("libx264", rate=10)
        stream.width, stream.height = 320, 256
        stream.gop_size = 1
        tracks = [media.add_stream(audio_codec, rate=48000) for _ in range(audio)]
        for k, track in enumerate(tracks):
            track.layout = "mono" if k % 2 else "stereo"
        for i in range(n):
            frame = sink.pull()
            frame.pts = i + (i // 3 if variable else 0)
            media.mux(stream.encode(frame))
            for track in tracks:
                sound = av.AudioFrame(format="s16", layout=track.layout.name, samples=4800)
                sound.sample_rate = 48000
                sound.time_base = Fraction(1, 48000)
                sound.pts = i * 4800
                for plane in sound.planes:
                    plane.update(bytes(plane.buffer_size))
                media.mux(track.encode(sound))
        for track in [stream, *tracks]:
            media.mux(track.encode())
    return path


def task(path, folder, workers=1):
    unit = ProcessUnit(str(path))
    unit.set_args(
        output_path=str(folder),
        output_format="mp4",
        process_limit=workers,
        watermark_method=c.WatermarkAlgorithm.TEXT_GOUFEI,
        watermark_content="TEST",
        attachment_data={"img_password": 4321, "wm_password": 1234},
        sample_type=c.SamplerType.FULL,
        TargetBitRate="8M",
        FFmpegPresent=c.FFmpegPreset.X264_UlTRAFAST,
    )
    unit.preference_args = {"OutputStructure": "dir"}
    return unit


@pytest.mark.parametrize("n,step", [(0, 3), (1, 4), (9, 4), (10, 3), (301, 300), (10, 1), (8, 4)])
def test_exact_ranges(n, step):
    assert [i for start, end in v.spitter(n, step) for i in range(start, end + 1)] == list(range(n))
    with pytest.raises(ValueError):
        v.spitter(n, 0)


def test_sampling():
    assert v.sample_indices(10, 12, 0, c.SamplerType.AVERAGE) == list(range(10))
    assert v.sample_indices(10, 2, 1, c.SamplerType.AVERAGE) == [0, 1, 5, 6]
    assert v.sample_indices(10, 2, 7, c.SamplerType.AVERAGE) == list(range(10))
    assert v.sample_indices(10, 12, 0, c.SamplerType.RANDOM) == list(range(10))
    assert v.sample_indices(10, 0, 1, c.SamplerType.MANUAL, "9,1,1") == [1, 2, 9]


@pytest.mark.parametrize(
    "n,audio,workers,step", [(1, 0, 1, 1), (9, 0, 1, 4), (10, 1, 2, 5), (10, 2, 1, 10)]
)
def test_roundtrip(tmp_path, n, audio, workers, step):
    source = make_video(tmp_path / "a.b.mp4", n, audio)
    unit = task(source, tmp_path / "out", workers)
    unit.slice_length = step
    assert unit.run(), unit.failure
    assert unit.completed and not unit.stopped and not unit.running
    video, sidecar = unit.saved_files
    info = g.probe(video, True)
    assert len(g.streams(info, "video")) == 1
    assert len(g.streams(info, "audio")) == audio
    assert int(info["streams"][0]["nb_read_frames"]) == n
    assert abs(float(info["streams"][0]["duration"]) - n / 10) < 0.01
    assert metadata.read(sidecar)["sample_list"] == list(range(n))
    if audio == 1 or n == 1:
        recovered = ExtracUnit(video, sidecar, workers).run()
        assert recovered and "TEST" in recovered[0]
    assert not list(video.parent.glob(".ivw-*"))


def test_vfr_and_seek(tmp_path):
    path = make_video(tmp_path / "v.mp4", variable=True)
    baseline = list(PyAv.frames(path))
    found = PyAv.extract_video_frames(path, [4, 5, 6, 7, 4])
    for frame, idx in zip(found, [4, 5, 6, 7, 4]):
        assert np.array_equal(frame, baseline[idx][2])
    unit = task(path, tmp_path / "out")
    unit.set_args(sample_type=c.SamplerType.MANUAL, manual_sample_sheet="3,6", sample_extend=0)
    assert unit.run(), unit.failure
    actual = list(PyAv.frames(unit.saved_files[0]))
    assert [f[1] for f in actual] == [f[1] for f in baseline]
    assert metadata.read(unit.saved_files[1])["sample_list"] == [3, 6]
    assert ExtracUnit(*unit.saved_files, 1).run() == [["TEST", "TEST"]]


def test_rotation(tmp_path):
    source = make_video(tmp_path / "v.mp4", 1)
    path = tmp_path / "rotated.mp4"
    # ISO BMFF track-header display matrix, 90 degrees counterclockwise.
    data = bytearray(source.read_bytes())
    header = data.index(b"tkhd") + 4
    offset = header + (52 if data[header] else 40)
    assert struct.unpack_from(">9i", data, offset) == (65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)
    struct.pack_into(">9i", data, offset, 0, -65536, 0, 65536, 0, 0, 0, 0, 1 << 30)
    path.write_bytes(data)
    frame = PyAv.extract_video_frames(path, [0])[0]
    assert frame.shape == (320, 256, 3)
    assert np.array_equal(frame, np.rot90(PyAv.extract_video_frames(source, [0])[0]))
    unit = task(path, tmp_path / "out")
    assert unit.run(), unit.failure
    assert PyAv.extract_video_frames(unit.saved_files[0], [0])[0].shape == frame.shape


@pytest.mark.parametrize("sheet", ["100", "-1", "1,2,", ""])
def test_invalid_manual_is_terminal(tmp_path, sheet):
    unit = task(make_video(tmp_path / "in.mp4"), tmp_path / "out")
    unit.set_args(sample_type=c.SamplerType.MANUAL, manual_sample_sheet=sheet)
    assert not unit.run()
    assert unit.state == State.FAILED and not unit.completed and not unit.running
    assert not unit.saved_files


def test_failure_and_conflicts(tmp_path, monkeypatch):
    path = make_video(tmp_path / "embedded.mp4", 1)
    before = path.read_bytes()
    assert not task(path, tmp_path).run()
    assert path.read_bytes() == before
    folder = tmp_path / "other"
    unit = task(path, folder)

    def invalid_output(*args):
        raise ValueError("bad output")

    monkeypatch.setattr(g, "verify_output", invalid_output)
    assert not unit.run()
    assert unit.error_occured and not list(folder.iterdir())
    existing = folder / "test.json"
    existing.write_bytes(b"old")
    file = tmp_path / "test.json"
    file.write_bytes(b"new")
    with pytest.raises(FileExistsError):
        outputs.publish([path, file], folder)
    assert existing.read_bytes() == b"old" and not (folder / path.name).exists()


def test_zip(tmp_path):
    source = make_video(tmp_path / "in.mp4", 1)
    unit = task(source, tmp_path / "out")
    unit.preference_args["OutputStructure"] = "zip-file"
    assert unit.run(), unit.failure
    with zipfile.ZipFile(unit.saved_files[0]) as z:
        assert set(z.namelist()) == {"embedded.mp4", "embedded.recover.json"}
    assert Path(pack_files_to_zip([str(source)], str(tmp_path))).is_file()


def test_invalid_candidate_and_short_text(monkeypatch):
    monkeypatch.setattr(watermarkdecoder, "rivagan_text_decoder", lambda *_: b"\xff".decode())
    assert decode_frame(np.zeros((256, 256, 3)), c.WatermarkAlgorithm.TEXT_RIVAGAN, [{}]) == []
    assert group_text([None, "A", "B", "中文", "TEST"]) == [["A"], ["B"], ["中文"], ["TEST"]]


@pytest.mark.parametrize(
    "tune,expected",
    [
        (c.FFmpegTune.X264_PSNR, "psnr"),
        (c.FFmpegTune.X264_SSIM, "ssim"),
        (c.FFmpegTune.X264_ZEROLANTENCY, "zerolatency"),
        (c.FFmpegTune.X264_STILLIMAGE, "stillimage"),
        (None, None),
    ],
)
def test_x264_options(tmp_path, tune, expected):
    args = g.encoder_options(c.Encoder.X264, c.BitRateControl.VBR, "2000k", "1M", tune, None, 10)
    assert args.options["bufsize"] == "4000000"
    assert args.options["rc-lookahead"] == "10"
    assert args.options.get("tune") == expected
    source = make_video(tmp_path / "sample.mp4", 1)
    frames = ((ts, pixels) for _, ts, pixels in PyAv.frames(source))
    g.encode_frames(source, tmp_path / "output.mp4", frames, args, 1, lambda: None)


def test_gpu_options():
    for enabled in [True, False]:
        args = g.encoder_options(
            c.Encoder.NVIDIA_H264,
            c.BitRateControl.VBR,
            "2000k",
            "1M",
            c.FFmpegTune.NV_H264_SLL,
            c.FFmpegPreset.NVIDIA_P3,
            two_pass=enabled,
        )
        assert args.options["tune"] == "ull"
        assert ("multipass" in args.options) == enabled
    assert (
        "tune"
        not in g.encoder_options(
            c.Encoder.AMD_H264, c.BitRateControl.CBR, None, "2000k", None, c.FFmpegPreset.AMD_SPEED
        ).options
    )


def test_last_frame_301(tmp_path):
    source = make_video(tmp_path / "boundary.mp4", 301)
    unit = task(source, tmp_path / "out")
    unit.set_args(
        slice_length=300, sample_type=c.SamplerType.MANUAL, manual_sample_sheet="300", sample_extend=0
    )
    assert unit.run(), unit.failure
    assert metadata.read(unit.saved_files[1])["sample_list"] == [300]
    assert ExtracUnit(*unit.saved_files, 1).run() == [["TEST"]]


def test_parallel_job_isolation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from BasicSystem import VirtualFileSystem as fs

    source = make_video(tmp_path / "video.mp4", 2)
    units = [task(source, tmp_path / str(i)) for i in range(2)]
    with ThreadPoolExecutor(2) as executor:
        assert all(list(executor.map(lambda unit: unit.run(), units)))
    for unit in units:
        assert all(path.is_file() for path in unit.saved_files)
        assert not list(Path(unit.output_path).glob(".ivw-*"))
    original = fs.base_path
    try:
        fs.base_path = tmp_path
        one, two = fs.WorkSpace(), fs.WorkSpace()
        one.create_workspace("a")
        two.create_workspace("a")
        one.after_processing()
        assert source.exists() and (tmp_path / str(two.mapping_list["a"])).is_dir()
    finally:
        fs.base_path = original


def test_encoder_failure(tmp_path, monkeypatch):
    source = make_video(tmp_path / "video.mp4", 1)
    monkeypatch.setitem(g.CODECS, c.Encoder.X264, "no_such_encoder")
    unit = task(source, tmp_path / "output")
    errors = []
    unit.OccurError.connect(lambda *_: errors.append(True))
    assert not unit.run()
    assert errors == [True] and unit.error_occured
    assert not list(Path(unit.output_path).iterdir())
    assert g.frame_rate({"avg_frame_rate": "0/0", "r_frame_rate": "30/1"}) == 30


def test_ncc_entry():
    import sys

    result = subprocess.check_output(
        [sys.executable, "-m", "modules.BlindWatermark_FireKeeper.ncc"], text=True
    )
    assert float(result.splitlines()[-2]) == pytest.approx(1)


def test_full_scan_and_sparse_decode(tmp_path, monkeypatch):
    import modules.ExtractUnit as extract

    source = make_video(tmp_path / "input.mp4", 5)
    job = task(source, tmp_path / "output")
    job.set_args(sample_type=c.SamplerType.MANUAL, manual_sample_sheet="1,4", sample_extend=0)
    assert job.run(), job.failure
    decoder = ExtracUnit(*job.saved_files, 1)
    calls = []

    def decode(*args):
        calls.append(True)
        return ["ok"]

    monkeypatch.setattr(extract, "decode_frame", decode)
    assert decoder.run() == [["ok"] * 2] and len(calls) == 2
    assert decoder.run(full_scan=True) == [["ok"] * 5] and len(calls) == 7


def test_publish_without_links(tmp_path, monkeypatch):
    import errno

    def no_links(*args):
        raise OSError(errno.ENOTSUP, "unsupported")

    monkeypatch.setattr(outputs.os, "link", no_links)
    root = tmp_path / "out"
    src = tmp_path / "a"
    src.write_bytes(b"first")
    (target,) = outputs.publish([src], root)
    src.write_bytes(b"second")
    with pytest.raises(FileExistsError):
        outputs.publish([src], root)
    assert target.read_bytes() == b"first"


def test_progress_resources_released(tmp_path):
    import threading
    import psutil

    source = make_video(tmp_path / "input.mp4", 1)
    process = psutil.Process()
    threads = set(threading.enumerate())
    before = process.num_fds() if hasattr(process, "num_fds") else None
    for i in range(3):
        unit = task(source, tmp_path / str(i))
        progress = []
        unit.update_progress.connect(lambda f, *args: progress.append(f))
        assert unit.run(), unit.failure
        assert progress == sorted(progress) and progress[-1] == 1
        assert ExtracUnit(*unit.saved_files, 1).run() == [["TEST"]]
    assert not set(threading.enumerate()) - threads
    if before is not None:
        assert process.num_fds() <= before + 1


@pytest.mark.parametrize(
    "suffix,audio_codec", [("mov", "aac"), ("mp4", "pcm_s16le"), ("mkv", "pcm_s16le")]
)
def test_embedded_backend(tmp_path, monkeypatch, suffix, audio_codec):
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("Unexpected subprocess"))
    source = make_video(tmp_path / "input.mov", 4, 2, audio_codec=audio_codec)
    job = task(source, tmp_path / "out")
    job.output_format = suffix
    assert job.run(), job.failure
    video = job.saved_files[0]
    assert g.duration(video) == pytest.approx(0.4, abs=0.05)
    with av.open(str(video)) as media:
        assert [s.codec_context.channels for s in media.streams.audio] == [2, 1]
        assert [s.codec_context.name for s in media.streams.audio] == [
            audio_codec if suffix == "mkv" else "aac"
        ] * 2
        assert {p.stream.index for p in media.demux() if p.size} == {0, 1, 2}
    assert ExtracUnit(*job.saved_files, 1).run()[0][0] == "TEST"


def test_add_audio(tmp_path):
    video = make_video(tmp_path / "video.mp4", 2)
    audio = make_video(tmp_path / "audio.mp4", 2, 1)
    dest = tmp_path / "merged.mp4"
    v.add_audio_to_video(video, audio, dest)
    result = g.probe(dest, True)
    assert len(g.streams(result, "audio")) == 1
    assert g.streams(result, "video")[0]["nb_read_frames"] == 2
    with pytest.raises(FileExistsError):
        v.add_audio_to_video(video, audio, dest)


@pytest.mark.parametrize("suffix", ["avi", "mkv"])
def test_queue_counts_decoded_frames_in_worker(tmp_path, suffix, monkeypatch):
    source = make_video(tmp_path / f"input.{suffix}", n=3, audio=1)
    from unittest.mock import Mock

    counter = Mock(wraps=v.get_frame_count)
    monkeypatch.setattr(v, "get_frame_count", counter)
    unit = task(source, tmp_path / "export")
    counter.assert_not_called()
    assert unit.run(), unit.failure
    assert counter.call_count == 1
    video, sidecar = unit.saved_files
    assert metadata.read(sidecar)["sample_list"] == [0, 1, 2]
    assert len(g.streams(g.probe(video), "audio")) == 1
    assert len(list(PyAv.frames(video))) == 3
    assert ExtracUnit(video, sidecar, 1).run()[0][0] == "TEST"


@pytest.mark.skipif(not g.available("dxv"), reason="PyAV has no DXV encoder")
def test_dxv_mov(tmp_path):
    unit = task(make_video(tmp_path / "test.mp4", 3, 1), tmp_path / "out")
    unit.FFmpegEncoder = c.Encoder.Resolume_DXV
    unit.output_format = "mov"
    assert unit.run(), unit.failure
    assert g.streams(g.probe(unit.saved_files[0]), "video")[0]["codec_name"] == "dxv"
