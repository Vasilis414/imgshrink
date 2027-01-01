"""What comes out: size, format, colour, metadata."""

import io
from pathlib import Path

import pytest
from PIL import Image, ImageCms, PngImagePlugin

from imgshrink import cli, core

GPS_IFD = 0x8825
ORIENTATION = 0x0112


def gps_exif(orientation=None):
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"
    exif[GPS_IFD] = {1: "N", 2: (51.0, 30.0, 0.0)}
    if orientation:
        exif[ORIENTATION] = orientation
    return exif


@pytest.mark.parametrize(
    "limits, expected",
    [
        ((100, None), (100, 60)),
        ((None, 30), (50, 30)),
        ((100, 30), (50, 30)),
        ((999, 999), (200, 120)),
        ((None, None), (200, 120)),
    ],
)
def test_fit_size_keeps_aspect_and_never_upscales(limits, expected):
    assert core.fit_size(200, 120, *limits) == expected


def test_resize(make):
    make("a.jpg")
    cli.main(["a.jpg", "--max-width", "50"])
    with Image.open("shrunk/a.jpg") as image:
        assert image.size == (50, 30)


@pytest.mark.parametrize("flag, extension, expected", [
    ("webp", ".webp", "WEBP"), ("jpeg", ".jpg", "JPEG"), ("png", ".png", "PNG"),
])
def test_convert(make, flag, extension, expected):
    make("a.bmp")
    assert cli.main(["a.bmp", "--format", flag]) == 0
    with Image.open(f"shrunk/a{extension}") as image:
        assert image.format == expected


def test_same_format_keeps_the_file_name(make):
    make("Photo.JPEG", quality=100)
    cli.main(["Photo.JPEG"])
    assert Path("shrunk/Photo.JPEG").exists()


def test_bmp_without_format_is_skipped(make, capsys):
    make("a.bmp")
    assert cli.main(["a.bmp"]) == 0
    assert "--format" in capsys.readouterr().err


def test_transparency_becomes_white_in_jpeg(make):
    Image.new("RGBA", (10, 10), (255, 0, 0, 0)).save("a.png")
    cli.main(["a.png", "-f", "jpg"])
    with Image.open("shrunk/a.jpg") as image:
        assert min(image.getpixel((5, 5))) > 245


def test_transparency_survives_webp(make):
    make("a.png", mode="RGBA")
    cli.main(["a.png", "-f", "webp"])
    with Image.open("shrunk/a.webp") as image:
        assert image.mode == "RGBA"


@pytest.mark.parametrize("target", ["jpeg", "png", "webp"])
def test_metadata_is_stripped_by_default(make, target):
    make("a.jpg", exif=gps_exif(), comment=b"home address", xmp=b"<x:xmpmeta>me</x:xmpmeta>")
    cli.main(["a.jpg", "-f", target])
    (output,) = Path("shrunk").iterdir()
    assert b"SecretCam" not in output.read_bytes()
    with Image.open(output) as image:
        image.load()
        assert not dict(image.getexif())
        assert not {"comment", "xmp", "exif"} & set(image.info)


def test_png_text_chunks_are_stripped_and_can_be_kept(make):
    chunks = PngImagePlugin.PngInfo()
    chunks.add_text("Author", "Someone Private")
    make("a.png", pnginfo=chunks)
    cli.main(["a.png", "--max-width", "100"])
    assert b"Someone Private" not in Path("shrunk/a.png").read_bytes()
    cli.main(["a.png", "--max-width", "100", "--keep-metadata", "--overwrite"])
    with Image.open("shrunk/a.png") as image:
        assert image.text["Author"] == "Someone Private"


@pytest.mark.parametrize("target", ["jpeg", "png", "webp"])
def test_keep_metadata(make, target):
    make("a.jpg", exif=gps_exif(), quality=100)
    cli.main(["a.jpg", "--keep-metadata", "-f", target])
    (output,) = Path("shrunk").iterdir()
    with Image.open(output) as image:
        image.load()
        assert image.getexif()[0x010F] == "SecretCam"


@pytest.mark.parametrize("extra", [[], ["--keep-metadata"]])
def test_camera_rotation_is_applied_once(make, extra):
    make("a.jpg", size=(200, 120), exif=gps_exif(orientation=6))
    cli.main(["a.jpg", *extra])
    with Image.open("shrunk/a.jpg") as image:
        assert image.size == (120, 200)
        assert image.getexif().get(ORIENTATION, 1) == 1


def test_colour_profile_is_kept(make):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    make("a.jpg", icc_profile=profile, quality=100)
    cli.main(["a.jpg", "-f", "webp"])
    with Image.open("shrunk/a.webp") as image:
        assert image.info.get("icc_profile") == profile


def test_quality_changes_size(make):
    make("a.png")
    cli.main(["a.png", "-f", "jpeg", "-q", "90", "-o", "high"])
    cli.main(["a.png", "-f", "jpeg", "-q", "20", "-o", "low"])
    assert Path("low/a.jpg").stat().st_size < Path("high/a.jpg").stat().st_size


def test_target_kb_is_met(make, capsys):
    make("a.png", size=(600, 400))
    cli.main(["a.png", "-f", "jpeg", "-q", "95", "-o", "full"])
    limit = Path("full/a.jpg").stat().st_size // 2 // 1024
    cli.main(["a.png", "-f", "jpeg", "-q", "95", "--target-kb", str(limit)])
    assert Path("shrunk/a.jpg").stat().st_size <= limit * 1024
    assert "to meet target" in capsys.readouterr().out


def test_unreachable_target_is_reported_not_fatal(make, capsys):
    make("a.jpg", size=(600, 400), quality=100)
    assert cli.main(["a.jpg", "--target-kb", "1"]) == 0
    assert "target not reached" in capsys.readouterr().out


def test_already_small_file_is_copied_unchanged(make, capsys):
    source = make("a.jpg", quality=10)
    assert cli.main(["a.jpg", "-q", "100"]) == 0
    assert Path("shrunk/a.jpg").read_bytes() == source.read_bytes()
    assert "already small" in capsys.readouterr().out


def test_metadata_is_removed_even_if_file_grows(make):
    make("a.jpg", quality=10, exif=gps_exif())
    cli.main(["a.jpg", "-q", "100"])
    assert b"SecretCam" not in Path("shrunk/a.jpg").read_bytes()


def test_cmyk_converts_to_webp(make):
    Image.new("CMYK", (10, 10)).save("a.jpg")
    assert cli.main(["a.jpg", "-f", "webp"]) == 0


def test_encode_writes_no_source_info():
    image = Image.new("RGB", (4, 4))
    image.info["comment"] = b"leak"
    assert b"leak" not in core.encode(image, "JPEG", 80, None, {})
    assert Image.open(io.BytesIO(core.encode(image, "PNG", 80, None, {}))).size == (4, 4)
