"""Performance invariants without machine-dependent wall-clock thresholds."""

from unittest.mock import Mock

import av
import numpy as np
import pytest

from BasicSystem.const import SamplerType, WatermarkAlgorithm as W
from modules import PyAv, VideoProcessor as vp, watermarkstamper
from modules.ExtractUnit import ExtracUnit, decode_frame
from modules.Slice import stamp_frame
from modules.blind_watermark_guofei import bwm_core
from tests.test_media_pipeline import make_video, task


@pytest.mark.parametrize(
    "shape,seed,image", [((256, 320), 1, False), ((271, 321), 42, False), ((256, 320), 42, True)]
)
def test_batch_identical_to_scalar(monkeypatch, shape, seed, image):
    # More than 1024 blocks, an incomplete final batch and odd edges.
    pixels = np.random.default_rng(seed).integers(30, 220, (*shape, 3), dtype=np.uint8)
    pattern = np.uint8(np.indices((8, 8)).sum(0) % 2) * 255
    content = np.repeat(pattern[:, :, None], 3, axis=2) if image else "TEST"
    method = W.IMAGE_GUOFEI if image else W.TEXT_GOUFEI
    params = dict(img_password=seed, wm_password=4321)
    batch, fields = stamp_frame(method, params, pixels, content)
    decoded = decode_frame(batch, method, [fields])[0]
    pool = bwm_core.AutoPool
    monkeypatch.setattr(bwm_core, "AutoPool", lambda **kw: pool("scalar", None))
    ref, old = stamp_frame(method, params, pixels, content)
    np.testing.assert_array_equal(batch, ref)
    assert fields == old
    result = decode_frame(batch, method, [old])[0]
    np.testing.assert_array_equal(decoded, result)
    if image:
        np.testing.assert_array_equal(result > 127, pattern > 127)
    else:
        assert result == content


def test_extraction_init_does_not_scan_and_invalid_json_fails_first(tmp_path, monkeypatch):
    invalid = tmp_path / "sample.json"
    invalid.write_text("{}")
    count = Mock(side_effect=AssertionError("unexpected scan"))
    monkeypatch.setattr(vp, "get_frame_count", count)
    job = ExtracUnit("large.avi", invalid, 1)
    assert job.run() is None
    count.assert_not_called()


def test_uint8_fast_path_and_float_validation(monkeypatch):
    src = np.zeros((128, 128, 3), dtype=np.uint8)
    result = np.ones_like(src)
    method = W.TEXT_FREQM
    params = dict(method="dwtDct", wmType="bytes")

    def run(value):
        monkeypatch.setattr(
            watermarkstamper, "freqmethod_text", lambda *a: (value, dict(params, length=32))
        )
        return stamp_frame(method, params, src, "TEST")[0]

    assert run(result) is result
    np.testing.assert_array_equal(run(result[:, ::-1]), result)
    assert run(result.astype(float) * 300).min() == 255
    with pytest.raises(ValueError):
        run(result.astype(float) * np.nan)
    with pytest.raises(ValueError):
        run(src)


def test_spawn_budget(monkeypatch):
    monkeypatch.setattr(vp.os, "cpu_count", lambda: 8)
    assert vp.worker_count(3, 3, W.TEXT_GOUFEI) == 1
    assert vp.worker_count(3, 10, W.TEXT_FREQM) == 1
    assert vp.worker_count(8, 300, W.TEXT_RIVAGAN) == 1
    assert vp.worker_count(3, 300, W.TEXT_GOUFEI) == 3
    assert vp.worker_count(1, 300, W.TEXT_GOUFEI) == 1


def test_native_pass_through_and_watermark(tmp_path):
    source = make_video(tmp_path / "s.mp4", n=6, audio=1, variable=True)
    frames = list(PyAv.frames(source, marked={2, 5}))
    assert [i for i, t, f in frames if isinstance(f, av.VideoFrame)] == [0, 1, 3, 4]
    unit = task(source, tmp_path / "out")
    unit.set_args(sample_type=SamplerType.MANUAL, manual_sample_sheet="2,5", sample_extend=0)
    assert unit.run(), unit.failure
    with av.open(str(unit.saved_files[0])) as out:
        assert len(out.streams.audio) == 1
    assert [t for i, t, f in PyAv.frames(unit.saved_files[0])] == [t for i, t, f in frames]
    assert ExtracUnit(*unit.saved_files, 1).run() == [["TEST", "TEST"]]


def test_compact_full_plan():
    points = vp.sample_indices(432000, 0, 0, SamplerType.FULL)
    assert isinstance(points, range) and points == range(432000)


def test_firekeeper_no_reallocation(monkeypatch):
    source = np.random.default_rng(71).integers(32, 220, (256, 256, 3), dtype=np.uint8)
    pattern = np.uint8(np.indices((7, 9)).sum(0) % 2) * 255
    params = dict(seed1=5, seed2=9, mod1=36, mod2=20)
    pixels, fields = stamp_frame(
        W.IMAGE_FIREKEEPER, params, source, np.repeat(pattern[:, :, None], 3, axis=2)
    )
    monkeypatch.setattr(np, "append", lambda *a: pytest.fail("reallocated"))
    result = decode_frame(pixels, W.IMAGE_FIREKEEPER, [fields])
    assert len(result) == 4
    np.testing.assert_array_equal(result[0] > 127, pattern > 127)


def test_coalesce_progress(tmp_path, monkeypatch):
    import modules.ProcessUnit as pu

    source = make_video(tmp_path / "s.mp4", n=20)
    unit = task(source, tmp_path / "out")
    unit.set_args(sample_type=SamplerType.MANUAL, manual_sample_sheet="0", sample_extend=0)
    updates = []
    unit.update_progress.connect(lambda value, *args: updates.append(value))
    monkeypatch.setattr(pu, "time", Mock(monotonic=lambda: 0.0, time=lambda: 1.0))
    assert unit.run(), unit.failure
    assert len(updates) == 3 and updates[-1] == 1 and updates == sorted(updates)


def test_sparse_mkv_single_pass_and_eof(tmp_path, monkeypatch):
    from modules import metadata

    source = make_video(tmp_path / "short.mkv", n=4)
    unit = task(source, tmp_path / "out")
    unit.set_args(
        output_format="mkv", sample_type=SamplerType.MANUAL, manual_sample_sheet="0", sample_extend=0
    )
    assert unit.run(), unit.failure
    video, sidecar = unit.saved_files
    count = Mock(wraps=vp.get_frame_count)
    monkeypatch.setattr(vp, "get_frame_count", count)
    assert ExtracUnit(video, sidecar, 1).run() == [["TEST"]]
    count.assert_called_once_with(video, allow_scan=False)
    bad = metadata.read(sidecar)
    bad["sample_list"] = [0, 99]
    invalid = tmp_path / "bad.json"
    metadata.write(invalid, bad)
    assert ExtracUnit(video, invalid, 1).run() is None
