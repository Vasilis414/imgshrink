"""Argument handling, directory scanning, bad files and reporting."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from imgshrink import __version__, cli


def test_directory_is_not_recursive_by_default(make):
    make("photos/a.jpg")
    make("photos/sub/b.jpg")
    cli.main(["photos"])
    assert sorted(os.listdir("shrunk")) == ["a.jpg"]


def test_recursive_keeps_the_folder_layout(make):
    make("photos/a.jpg")
    make("photos/sub/b.jpg")
    cli.main(["photos", "-r"])
    assert Path("shrunk/a.jpg").exists() and Path("shrunk/sub/b.jpg").exists()


def test_hidden_and_unrelated_files_are_ignored(make):
    make("photos/a.jpg")
    Path("photos/notes.txt").write_text("hi")
    Path("photos/._a.jpg").write_bytes(b"junk")
    assert cli.main(["photos"]) == 0
    assert os.listdir("shrunk") == ["a.jpg"]


def test_names_that_collide_after_conversion_both_survive(make):
    make("a.jpg")
    make("a.png")
    cli.main(["a.jpg", "a.png", "-f", "webp"])
    assert sorted(os.listdir("shrunk")) == ["a-2.webp", "a.webp"]


def test_same_file_twice_is_processed_once(make, capsys):
    make("a.jpg")
    cli.main(["a.jpg", "a.jpg"])
    assert "Total: 1 file(s)" in capsys.readouterr().out


def test_bad_files_are_reported_and_others_still_done(make, capsys):
    good = make("photos/good.jpg", quality=100)
    Path("photos/corrupt.jpg").write_bytes(b"not a jpeg")
    Path("photos/cut.jpg").write_bytes(good.read_bytes()[:300])
    assert cli.main(["photos"]) == 0
    captured = capsys.readouterr()
    assert "corrupt.jpg" in captured.err and "cut.jpg" in captured.err
    assert "2 failed" in captured.out
    assert os.listdir("shrunk") == ["good.jpg"]


def test_exit_1_when_everything_fails(make):
    Path("x.jpg").write_text("nope")
    assert cli.main(["x.jpg"]) == 1


def test_missing_path(make, capsys):
    assert cli.main(["nowhere.jpg"]) == 1
    assert "no such file" in capsys.readouterr().err


def test_empty_directory(make, capsys):
    os.mkdir("empty")
    assert cli.main(["empty"]) == 1
    assert "No images found" in capsys.readouterr().err


def test_output_that_is_a_file_is_rejected(make):
    make("a.jpg")
    Path("out").write_text("")
    assert cli.main(["a.jpg", "-o", "out"]) == 2


@pytest.mark.parametrize(
    "bad",
    [["-q", "0"], ["-q", "101"], ["--max-width", "0"], ["--target-kb", "x"], ["-f", "gif"]],
)
def test_invalid_options(make, bad):
    make("a.jpg")
    with pytest.raises(SystemExit) as stop:
        cli.main(["a.jpg", *bad])
    assert stop.value.code == 2
    assert not Path("shrunk").exists()


def test_format_flag_ignores_case(make):
    make("a.jpg")
    assert cli.main(["a.jpg", "-f", "WebP"]) == 0


def test_report_lines_and_total(make, capsys):
    make("a.jpg", quality=100)
    make("b.jpg", quality=100)
    cli.main(["a.jpg", "b.jpg"])
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("a.jpg -> ") and "% saved" in lines[0]
    assert lines[2].startswith("Total: 2 file(s)")


@pytest.mark.parametrize("size, text", [(0, "0 B"), (2048, "2.0 KB"), (3 * 1024**2, "3.0 MB")])
def test_human_sizes(size, text):
    assert cli.human(size) == text


def test_saving_wording():
    assert cli.saving(100, 25) == "75.0% saved"
    assert cli.saving(100, 150) == "50.0% larger"


def test_module_entry_point():
    source = Path(__file__).resolve().parents[1] / "src"
    result = subprocess.run(
        [sys.executable, "-m", "imgshrink", "--version"],
        env={**os.environ, "PYTHONPATH": str(source)},
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert __version__ in result.stdout
