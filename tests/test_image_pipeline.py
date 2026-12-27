import numpy as np
import cv2
import pytest
from PIL import Image
from BasicSystem import const as c
from modules.ImageDecoder import ImageDecoder
from modules.ImageProcessUnit import ImageProcessUnit
from modules import metadata
from modules.Slice import stamp_frame
from modules.watermarkdecoder import firekeeper_image_decoder


def make_image(path, size=256):
    image = np.random.default_rng(42).integers(30, 220, (size, size, 3), dtype=np.uint8)
    assert cv2.imwrite(str(path), image)
    return image


def image_task(path, output, **options):
    return ImageProcessUnit(
        [str(path)],
        c.WatermarkAlgorithm.TEXT_GOUFEI,
        {"wm_password": 4321, "img_password": 1234},
        str(output),
        content="TEST",
        **options,
    )


@pytest.mark.parametrize("ext", list(c.IMAGE_TYPE))
def test_exif_roundtrip(tmp_path, ext):
    path = tmp_path / "trip.01.png"
    make_image(path)
    job = image_task(path, tmp_path / "out", ext=ext)
    assert job.run()
    output = job.succeeded[0]
    assert output.stem == "trip.01"
    assert metadata.read_image(output)["parameters"]["wm_password"] == 4321
    decoder = ImageDecoder([dict(image=output, type="exif")])
    result = []
    progress = []
    decoder.process_over.connect(result.extend)
    decoder.process_percentage.connect(progress.append)
    decoder.check_and_run()
    assert progress == [1.0]
    assert result == [[c.WatermarkAlgorithm.TEXT_GOUFEI, "TEST"]]


def test_json_and_batch_errors(tmp_path):
    source = tmp_path / "name.a.png"
    make_image(source)
    out = tmp_path / "out"
    tiny = tmp_path / "name.b.png"
    make_image(tiny, 16)
    job = image_task(source, out, output_method="json")
    job.image.insert(0, str(tiny))
    assert not job.run()
    assert job.failed == [str(tiny)] and not (out / "name.b.png").exists()
    path = job.succeeded[0]
    assert not Image.open(path).getexif()
    data = metadata.read(path.with_suffix(".json"))
    decoder = ImageDecoder([dict(image=path, type="json", data=data)])
    decoder.check_and_run()
    assert decoder._result == [[c.WatermarkAlgorithm.TEXT_GOUFEI, "TEST"]]
    before = source.read_bytes()
    assert not image_task(source, tmp_path).run()
    assert source.read_bytes() == before


def test_tiny_frequency_fails(tmp_path):
    source = tmp_path / "tiny.png"
    make_image(source, 32)
    job = ImageProcessUnit(
        [str(source)],
        c.WatermarkAlgorithm.TEXT_FREQM,
        {"method": "dwtDct", "wmType": "bytes"},
        str(tmp_path / "out"),
        content="TEST",
    )
    assert not job.run()
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize("seed", [0, 42])
def test_firekeeper_seed(tmp_path, seed):
    frame = make_image(tmp_path / "frame.png")
    pattern = np.uint8(np.indices((8, 8)).sum(0) % 2) * 255
    pixels, fields = stamp_frame(
        c.WatermarkAlgorithm.IMAGE_FIREKEEPER,
        {"seed1": seed, "seed2": 100, "mod1": 36, "mod2": 20},
        frame,
        cv2.cvtColor(pattern, cv2.COLOR_GRAY2BGR),
    )
    result = firekeeper_image_decoder(pixels, fields)[0]
    assert np.array_equal(result > 127, pattern > 127)


def test_missing_comment(tmp_path):
    path = tmp_path / "a.png"
    make_image(path)
    with pytest.raises(ValueError):
        metadata.read_image(path)


@pytest.mark.parametrize(
    "method,codec",
    [(c.WatermarkAlgorithm.TEXT_FREQM, "dwtDct"), (c.WatermarkAlgorithm.TEXT_RIVAGAN, "rivaGan")],
)
def test_frequency_and_model_decode(method, codec, tmp_path):
    from pathlib import Path
    from modules.ExtractUnit import decode_frame

    picture = cv2.imread(str(Path(__file__).resolve().parents[1] / "assets/image/reisa.jpg"))
    example = cv2.resize(picture, (320, 256))
    params = dict(method=codec, wmType="bytes")
    if codec == "rivaGan":
        noise = make_image(tmp_path / "noise.png")
        marked, fields = stamp_frame(method, params, noise, "TEST")
        assert isinstance(decode_frame(marked, method, [fields]), list)
    marked, fields = stamp_frame(method, params, example, "TEST")
    assert decode_frame(marked, method, [fields]) == ["TEST"]


def test_guofei_image_and_capacity(tmp_path):
    from modules.ExtractUnit import decode_frame

    method = c.WatermarkAlgorithm.IMAGE_GUOFEI
    frame = make_image(tmp_path / "frame.png")
    pattern = np.uint8(np.indices((8, 8)).sum(0) % 2) * 255
    pixels, fields = stamp_frame(
        method,
        {"img_password": 123, "wm_password": 456},
        frame,
        cv2.cvtColor(pattern, cv2.COLOR_GRAY2BGR),
    )
    result = decode_frame(pixels, method, [fields])[0]
    assert np.array_equal(result > 127, pattern > 127)
    with pytest.raises(ValueError):
        decode_frame(pixels, method, [dict(fields, len_wm=(512, 512))])
