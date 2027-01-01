"""Command-line interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, core

DEFAULT_OUTPUT = "shrunk"
FORMATS = {"jpeg": "JPEG", "jpg": "JPEG", "png": "PNG", "webp": "WEBP"}


def positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def quality(text: str) -> int:
    value = positive_int(text)
    if value > 100:
        raise argparse.ArgumentTypeError("quality must be between 1 and 100")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imgshrink",
        description="Compress, resize and convert images locally. "
        f"Originals are left alone; results go to ./{DEFAULT_OUTPUT}/ unless told otherwise.",
    )
    parser.add_argument("paths", nargs="+", metavar="PATH", help="image files or directories")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("-o", "--output", metavar="DIR", help=f"default: {DEFAULT_OUTPUT}")
    where.add_argument("--in-place", action="store_true", help="REPLACE the original files")
    parser.add_argument("-r", "--recursive", action="store_true", help="include subdirectories")
    parser.add_argument(
        "-q", "--quality", type=quality, default=80, help="1-100 for JPEG/WebP (default: 80)"
    )
    parser.add_argument("--max-width", type=positive_int, metavar="PX")
    parser.add_argument("--max-height", type=positive_int, metavar="PX")
    parser.add_argument(
        "-f", "--format", choices=sorted(FORMATS), type=str.lower, help="convert to this format"
    )
    parser.add_argument(
        "--target-kb",
        type=positive_int,
        metavar="KB",
        help="try to get each file under this size by lowering quality",
    )
    parser.add_argument(
        "--keep-metadata", action="store_true", help="keep EXIF/GPS/XMP (removed by default)"
    )
    parser.add_argument(
        "--overwrite", action="store_true", help="replace files already in the output directory"
    )
    parser.add_argument(
        "-n", "--dry-run", action="store_true", help="show the savings, write nothing"
    )
    parser.add_argument("--version", action="version", version=f"imgshrink {__version__}")
    return parser


def human(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def saving(before: int, after: int) -> str:
    if not before:
        return "0.0% saved"
    change = (before - after) / before * 100
    return f"{change:.1f}% saved" if change >= 0 else f"{-change:.1f}% larger"


def describe(result: core.Result) -> str:
    if result.status in ("skipped", "failed"):
        return f"{result.status}: {result.source}: {result.note}"
    arrow = "" if result.destination == result.source else f" -> {result.destination}"
    line = (
        f"{result.source}{arrow}  {human(result.before)} -> {human(result.after)} "
        f"({saving(result.before, result.after)})"
    )
    return f"{line}  [{result.note}]" if result.note else line


def summarise(results, dry_run: bool) -> str:
    done = [r for r in results if r.status in ("written", "kept")]
    before = sum(r.before for r in done)
    after = sum(r.after for r in done)
    text = (
        f"Total: {len(done)} file(s), {human(before)} -> {human(after)} ({saving(before, after)})"
    )
    for status in ("skipped", "failed"):
        count = sum(r.status == status for r in results)
        if count:
            text += f", {count} {status}"
    return text + ("  (dry run: nothing written)" if dry_run else "")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    output_dir = None if args.in_place else Path(args.output or DEFAULT_OUTPUT)
    if output_dir is not None and output_dir.exists() and not output_dir.is_dir():
        print(f"imgshrink: --output is not a directory: {output_dir}", file=sys.stderr)
        return 2

    options = core.Options(
        quality=args.quality,
        max_width=args.max_width,
        max_height=args.max_height,
        format=FORMATS[args.format] if args.format else None,
        target_bytes=args.target_kb * 1024 if args.target_kb else None,
        keep_metadata=args.keep_metadata,
        in_place=args.in_place,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
    )
    files, results = core.discover(args.paths, args.recursive, output_dir)
    for problem in results:
        print(describe(problem), file=sys.stderr)

    processor = core.Processor(options, output_dir, [source for source, _ in files])
    try:
        for source, relative in files:
            result = processor.process(source, relative)
            results.append(result)
            bad = result.status in ("skipped", "failed")
            print(describe(result), file=sys.stderr if bad else sys.stdout, flush=True)
    except KeyboardInterrupt:
        print("\nInterrupted; finished files are complete.", file=sys.stderr)
        return 130

    if not results:
        print("No images found. Use -r to include subdirectories.", file=sys.stderr)
        return 1
    print(summarise(results, args.dry_run))
    statuses = {r.status for r in results}
    return 1 if "failed" in statuses and not statuses & {"written", "kept"} else 0
