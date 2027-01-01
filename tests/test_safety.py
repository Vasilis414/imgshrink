"""Originals must survive unless --in-place is given."""

import os
from pathlib import Path

import pytest
from PIL import Image

from imgshrink import cli


def test_default_writes_to_separate_directory_and_keeps_original(make):
    source = make("a.jpg", quality=100)
    original = source.read_bytes()
    assert cli.main(["a.jpg"]) == 0
    assert source.read_bytes() == original
    assert Path("shrunk/a.jpg").stat().st_size < len(original)


def test_dry_run_writes_nothing(make, capsys):
    source = make("a.jpg", quality=100)
    original = source.read_bytes()
    assert cli.main(["a.jpg", "--dry-run"]) == 0
    assert os.listdir() == ["a.jpg"] and source.read_bytes() == original
    out = capsys.readouterr().out
    assert "saved" in out and "dry run" in out


def test_dry_run_in_place_changes_nothing(make):
    source = make("a.png")
    original = source.read_bytes()
    cli.main(["a.png", "--in-place", "-f", "webp", "-n"])
    assert os.listdir() == ["a.png"] and source.read_bytes() == original


def test_existing_output_is_not_overwritten(make, capsys):
    make("a.jpg", quality=100)
    Path("shrunk").mkdir()
    Path("shrunk/a.jpg").write_bytes(b"precious")
    assert cli.main(["a.jpg"]) == 0
    assert Path("shrunk/a.jpg").read_bytes() == b"precious"
    assert "--overwrite" in capsys.readouterr().err
    cli.main(["a.jpg", "--overwrite"])
    assert Path("shrunk/a.jpg").read_bytes() != b"precious"


@pytest.mark.parametrize("extra", [[], ["--overwrite"]])
def test_output_onto_the_original_is_refused(make, capsys, extra):
    source = make("a.jpg", quality=100)
    original = source.read_bytes()
    cli.main(["a.jpg", "-o", ".", *extra])
    assert source.read_bytes() == original
    assert "overwrite an original" in capsys.readouterr().err


def test_overwrite_cannot_replace_another_input(make):
    make("photos/a.png")
    other = make("out/a.webp")
    original = other.read_bytes()
    cli.main(["photos/a.png", "out/a.webp", "-o", "out", "-f", "webp", "--overwrite"])
    assert other.read_bytes() == original


def test_output_directory_is_not_reprocessed(make):
    make("a.jpg", quality=100)
    cli.main([".", "-r"])
    cli.main([".", "-r"])
    assert not Path("shrunk/shrunk").exists()
    assert sorted(os.listdir("shrunk")) == ["a.jpg"]


def test_input_that_is_the_output_directory_is_rejected(make, capsys):
    make("shrunk/a.jpg")
    assert cli.main(["shrunk"]) == 1
    assert "is the output directory" in capsys.readouterr().err


def test_output_above_the_input_still_scans_subfolders(make):
    source = make("work/photos/sub/a.jpg", quality=100)
    original = source.read_bytes()
    assert cli.main(["work/photos", "-r", "-o", "work"]) == 0
    assert Path("work/sub/a.jpg").exists() and source.read_bytes() == original


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions")
def test_unreadable_folder_is_reported(make, capsys):
    make("photos/a.jpg")
    make("photos/locked/b.jpg")
    os.chmod("photos/locked", 0)
    try:
        assert cli.main(["photos", "-r"]) == 0
    finally:
        os.chmod("photos/locked", 0o755)
    assert "locked" in capsys.readouterr().err


def test_in_place_replaces_original(make):
    source = make("a.jpg", quality=100)
    size = source.stat().st_size
    os.utime(source, (1_000_000, 1_000_000))
    assert cli.main(["a.jpg", "--in-place"]) == 0
    assert source.stat().st_size < size
    assert source.stat().st_mtime == 1_000_000
    assert os.listdir() == ["a.jpg"]


def test_in_place_conversion_removes_old_file_only_after_writing(make):
    make("a.png")
    cli.main(["a.png", "--in-place", "-f", "webp"])
    assert os.listdir() == ["a.webp"]


def test_in_place_conversion_does_not_clobber_a_neighbour(make):
    source = make("a.png")
    Path("a.webp").write_bytes(b"precious")
    cli.main(["a.png", "--in-place", "-f", "webp"])
    assert Path("a.webp").read_bytes() == b"precious" and source.exists()


def test_failed_write_leaves_original_and_no_temp_file(make, monkeypatch):
    source = make("a.jpg", quality=100)
    original = source.read_bytes()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    assert cli.main(["a.jpg", "--in-place"]) == 1
    assert source.read_bytes() == original and os.listdir() == ["a.jpg"]


def test_output_and_in_place_are_exclusive(make):
    make("a.jpg")
    with pytest.raises(SystemExit) as stop:
        cli.main(["a.jpg", "--in-place", "-o", "x"])
    assert stop.value.code == 2


def test_animated_images_are_left_alone(make, capsys):
    frames = [Image.new("RGB", (20, 20), colour) for colour in ("red", "blue")]
    frames[0].save("a.webp", save_all=True, append_images=frames[1:])
    original = Path("a.webp").read_bytes()
    assert cli.main(["a.webp", "--in-place"]) == 0
    assert Path("a.webp").read_bytes() == original
    assert "animated" in capsys.readouterr().err
