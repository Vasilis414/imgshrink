"""Optional HEIC/HEIF decoding, conversion and safety."""

from pathlib import Path

import pytest
from PIL import Image

from imgshrink import cli, core


@pytest.fixture
def heif_image(tmp_path, monkeypatch):
    pytest.importorskip("pillow_heif")
    monkeypatch.chdir(tmp_path)

    def create(name="photo.heic"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Asymmetric colours and EXIF rotation exercise the real decoder's
        # container transformation, not a mocked orientation flag.
        image = Image.new("RGB", (64, 32), "red")
        image.paste("blue", (32, 0, 64, 32))
        exif = image.getexif()
        exif[274] = 6
        exif[270] = "private description"
        image.save(path, format="HEIF", exif=exif.tobytes(), quality=95)
        return path

    return create


@pytest.mark.skipif(core.HEIF_AVAILABLE, reason="HEIC extra is installed")
@pytest.mark.parametrize("extension", [".HEIC", ".heif"])
def test_missing_extra_explicit_file_and_scan(make, capsys, extension):
    make("photos/a.jpg")
    path = Path("photos/photo" + extension)
    path.write_bytes(b"not readable without the optional decoder")
    assert cli.main([str(path), "-f", "png"]) == 1
    assert "imgshrink[heic]" in capsys.readouterr().err
    assert not Path("shrunk").exists()
    assert cli.main(["photos", "-f", "png"]) == 0
    assert sorted(p.name for p in Path("shrunk").iterdir()) == ["a.png"]
    assert path.exists()


@pytest.mark.parametrize("extension", [".HEIC", ".heif"])
def test_heif_scan_requires_format(heif_image, capsys, extension):
    source = heif_image("photos/sub/photo" + extension)
    original = source.read_bytes()
    assert cli.main(["photos", "-r"]) == 0
    assert "pass --format" in capsys.readouterr().err
    assert not Path("shrunk").exists()
    assert cli.main(["photos", "-r", "-f", "png"]) == 0
    assert Path("shrunk/sub/photo.png").exists()
    assert source.read_bytes() == original


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
@pytest.mark.parametrize("keep_metadata", [False, True])
def test_heif_conversion_orientation_and_metadata(heif_image, fmt, keep_metadata):
    source = heif_image()
    original = source.read_bytes()
    with Image.open(source) as decoded:
        assert decoded.size == (32, 64)
        assert decoded.getexif()[270] == "private description"
        assert decoded.getpixel((5, 5))[0] > 200
        assert decoded.getpixel((5, 58))[2] > 200
    args = [str(source), "-f", fmt]
    if keep_metadata:
        args.append("--keep-metadata")
    assert cli.main(args) == 0
    suffix = "jpg" if fmt == "jpeg" else fmt
    with Image.open(Path("shrunk") / f"photo.{suffix}") as converted:
        assert converted.format == fmt.upper()
        assert converted.size == (32, 64)
        assert converted.getpixel((5, 5))[0] > 200
        assert converted.getpixel((5, 58))[2] > 200
        assert converted.getexif().get(274, 1) == 1
        if keep_metadata:
            assert converted.getexif()[270] == "private description"
        else:
            assert not converted.getexif()
    assert source.read_bytes() == original


@pytest.mark.parametrize("fmt", ["heic", "heif"])
def test_heif_is_not_an_output_format(make, fmt):
    make("a.jpg")
    with pytest.raises(SystemExit) as stop:
        cli.main(["a.jpg", "-f", fmt])
    assert stop.value.code == 2
    assert not Path("shrunk").exists()


def test_heif_multi_image_is_skipped(heif_image, capsys):
    source = heif_image("multi.heic")
    first = Image.new("RGB", (32, 32), "red")
    second = Image.new("RGB", (32, 32), "blue")
    first.save(source, format="HEIF", save_all=True, append_images=[second])
    original = source.read_bytes()
    assert cli.main([str(source), "-f", "png"]) == 0
    assert "animated or multi-page" in capsys.readouterr().err
    assert not Path("shrunk").exists()
    assert source.read_bytes() == original


def test_heif_dry_run_in_place_preserves_source(heif_image):
    source = heif_image()
    original = source.read_bytes()
    assert cli.main([str(source), "-f", "png", "--in-place", "--dry-run"]) == 0
    assert source.read_bytes() == original
    assert not Path("photo.png").exists()
    assert cli.main([str(source), "-f", "png", "--in-place"]) == 0
    assert not source.exists()
    with Image.open("photo.png") as image:
        assert image.size == (32, 64)
