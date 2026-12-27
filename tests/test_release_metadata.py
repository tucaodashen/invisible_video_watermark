import hashlib
import zipfile
from unittest.mock import Mock
import pytest
from BasicSystem import const as c
from modules import metadata as m, update_check, multithread_downloader as dl
from updater.aoba_updater import update


def digest(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def test_stage_preserves_files(tmp_path):
    archive = tmp_path / "archive.zip"
    config = tmp_path / "setting.json"
    config.write_text("{}")
    video = tmp_path / "video.mov"
    video.write_bytes(b"original")
    archive.write_bytes(b"broken")
    with pytest.raises(zipfile.BadZipFile):
        update(archive, digest(archive.read_bytes()), root=tmp_path)
    for unsafe in ("../x", "C:/x", "/x", "a/../b"):
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr(unsafe, b"")
        with pytest.raises(ValueError):
            update(archive, digest(archive.read_bytes()), root=tmp_path)
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("IVW_Omicron.exe", b"demo")
        z.writestr("assets/test", b"ok")
    with pytest.raises(ValueError):
        update(archive, digest(b"wrong"), root=tmp_path)
    target = update(archive, digest(archive.read_bytes()), root=tmp_path)
    assert (target / "setting.json").read_text() == config.read_text() == "{}"
    assert video.read_bytes() == b"original"


def test_update_check(monkeypatch):
    response = Mock()
    monkeypatch.setattr(update_check.requests, "get", lambda *a, **kw: response)
    for tag in ("v0.1.0-test", c.__version__):
        response.json.return_value = {"tag_name": tag}
        assert update_check.latest() is None
    response.json.return_value = {"tag_name": "v1.0.0"}
    assert update_check.latest(metadata_only=True) == ["v1.0.0", "", None]
    with pytest.raises(ValueError):
        update_check.latest()
    response.json.return_value["assets"] = [
        dict(
            name="Windows_amd64.zip",
            digest=digest(b"a"),
            browser_download_url=f"https://github.com/{c.owner}/{c.name}/releases/download/v1.0.0/Windows_amd64.zip",
        )
    ]
    assert update_check.latest()[0] == "v1.0.0"
    response.raise_for_status.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        update_check.latest()


@pytest.mark.parametrize(
    "status,content_range,ok",
    [(200, "", False), (206, "bytes 1-2/4", False), (206, "bytes 0-3/4", True)],
)
def test_download(monkeypatch, tmp_path, status, content_range, ok):
    from unittest.mock import MagicMock

    head = MagicMock()
    head.__enter__.return_value.headers = {"Content-Length": "4", "ETag": "a", "Accept-Ranges": "bytes"}
    response = MagicMock()
    r = response.__enter__.return_value
    r.status_code = status
    r.headers = {"Content-Range": content_range}
    r.iter_content.return_value = [b"good"]
    monkeypatch.setattr(dl.requests, "head", Mock(return_value=head))
    monkeypatch.setattr(dl.requests, "get", Mock(return_value=response))
    target = tmp_path / "app.zip"
    target.write_bytes(b"old")
    (tmp_path / "app.zip.part0").write_bytes(b"evil")
    job = dl.MultiThreadDownloader("test", target, digest(b"good"), 1)
    finished = []
    job.download_finished.connect(lambda status, *_: finished.append(status))
    job._run_download()
    assert finished == [ok]
    assert target.read_bytes() == (b"good" if ok else b"old")


def test_metadata(tmp_path):
    file = tmp_path / "a.pkl"
    file.write_bytes(b"not a supported format")
    with pytest.raises(ValueError):
        m.read(file)
    with pytest.raises(ValueError):
        m.preset_path(tmp_path, "../escape")
    data = dict(
        version=c.__version__,
        watermark_method=1,
        sample_list=[0],
        attachment_data=[dict(img_password=3, wm_password=1, len_wm=20)],
    )
    assert m.recovery(data, 2)["watermark_method"] == c.WatermarkAlgorithm.TEXT_GOUFEI
    for bad in [
        dict(sample_list=[-1]),
        dict(sample_list=[2]),
        dict(sample_list=[0, 0]),
        dict(attachment_data=[{}]),
        dict(watermark_method=72),
        dict(version="new"),
        dict(run=0),
    ]:
        with pytest.raises(ValueError):
            m.recovery({**data, **bad}, 2)
    template = dict(
        c.process_unit_template,
        watermark_method=c.WatermarkAlgorithm.TEXT_GOUFEI,
        attachment_data=dict(img_password=3, wm_password=1),
        output_name="embedded",
        sample_times=3,
        sample_extend=0,
        slice_length=1,
        process_limit=1,
        output_format="mp4",
        BitRateControl=c.BitRateControl.CBR,
        FFmpegEncoder=c.Encoder.X264,
        sample_type=c.SamplerType.FULL,
    )
    path = m.preset_path(tmp_path, "demo")
    m.save_preset(path, template)
    assert m.preset(m.read(path)) == template
    with pytest.raises(ValueError):
        m.preset(dict(m.read(path), run="invalid"))


def test_private_diagnostics(tmp_path, monkeypatch):
    import io
    import tarfile
    import zstandard
    from modules.error_feedback_related import pack_error

    monkeypatch.chdir(tmp_path)
    log = tmp_path / "temp.log"
    log.write_text("2026-01-01 12:00:00.123 | DEBUG | task | wm_password=123456789\nSECRET")
    report = tmp_path / "report.zst"
    stack = 'File "/usr/SECRET/a.py", line 8, in process\nwm_password=123456789'
    pack_error([("SECRET", "ERROR", stack, [], str(log))], False, report)
    raw = zstandard.ZstdDecompressor().decompress(report.read_bytes())
    assert b"SECRET" not in raw and b"123456789" not in raw
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        assert b"a.py 8 process" in archive.extractfile("diagnostics/error-0.txt").read()
        assert b"DEBUG" in archive.extractfile("diagnostics/events.txt").read()


def test_cpu_provider():
    import onnxruntime as ort

    assert "CPUExecutionProvider" in ort.get_available_providers()


def test_legacy_conversion(tmp_path, monkeypatch):
    import pickle
    from pathlib import Path
    from modules.migrate_legacy import convert

    converted = tmp_path / "preset.json"
    convert(Path(__file__).resolve().parents[1] / "preset/114.pickle", converted)
    assert m.preset(m.read(converted))["version"] == c.__version__
    fields = dict(img_password=4, wm_password=5, len_wm=31)
    data = dict(
        version=c.__version__,
        watermark_method=c.WatermarkAlgorithm.TEXT_GOUFEI,
        sample_list=[1, 0, 0],
        attachment_data=[fields, dict(fields)],
    )
    source = tmp_path / "old.pkl"
    source.write_bytes(pickle.dumps(data, protocol=5))
    recovery = tmp_path / "example.recover.json"
    convert(source, recovery, 2)
    assert m.recovery(m.read(recovery), 2)["sample_list"] == [0, 1]
    source.write_bytes(pickle.dumps(object()))
    with pytest.raises(ValueError):
        convert(source, tmp_path / "invalid.json")
    monkeypatch.setattr(m, "MAX_BYTES", 3)
    with pytest.raises(ValueError):
        m.read(converted)
