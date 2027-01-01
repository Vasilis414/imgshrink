"""Find images, re-encode them, and write the results without harming originals."""

from __future__ import annotations

import io
import os
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, PngImagePlugin

try:
    from pillow_heif import register_heif_opener
except ImportError:
    HEIF_AVAILABLE = False
else:
    register_heif_opener()
    HEIF_AVAILABLE = True

#: Formats that can be written, with the extension used for new names.
OUTPUT_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
EXTENSIONS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
#: Extensions picked up when scanning a directory.
HEIF_EXTENSIONS = frozenset({".heic", ".heif"})
SCAN_EXTENSIONS = frozenset(EXTENSIONS) | {".gif", ".bmp", ".tif", ".tiff"}
if HEIF_AVAILABLE:
    SCAN_EXTENSIONS |= HEIF_EXTENSIONS
MIN_TARGET_QUALITY = 10
XMP_KEY = "XML:com.adobe.xmp"


@dataclass(frozen=True)
class Options:
    quality: int = 80
    max_width: int | None = None
    max_height: int | None = None
    format: str | None = None  # a key of OUTPUT_FORMATS, or None to keep
    target_bytes: int | None = None
    keep_metadata: bool = False
    in_place: bool = False
    overwrite: bool = False
    dry_run: bool = False


@dataclass
class Result:
    source: Path
    status: str  # "written", "kept", "skipped" or "failed"
    destination: Path | None = None
    before: int = 0
    after: int = 0
    note: str = ""


def discover(paths, recursive: bool, output_dir: Path | None):
    """Return ``(files, problems)``; files are ``(source, relative_name)`` pairs.

    Directory scans skip hidden entries, symlinks and the output directory.
    """
    files: list[tuple[Path, Path]] = []
    problems: list[Result] = []
    seen: set[Path] = set()

    def add(source: Path, relative: Path) -> None:
        key = source.resolve()
        if key not in seen:
            seen.add(key)
            files.append((source, relative))

    output = None if output_dir is None else output_dir.resolve()

    def unreadable(error: OSError) -> None:
        problems.append(Result(Path(error.filename), "failed", note=error.strerror or str(error)))

    for path in map(Path, paths):
        if path.is_file():
            add(path, Path(path.name))
        elif not path.is_dir():
            problems.append(Result(path, "failed", note="no such file or directory"))
        elif path.resolve() == output:
            problems.append(
                Result(path, "failed", note="is the output directory; use another --output")
            )
        else:
            for root, dirs, names in os.walk(path, onerror=unreadable):
                here = Path(root)
                dirs[:] = sorted(
                    d
                    for d in dirs
                    if recursive and not d.startswith(".") and (here / d).resolve() != output
                )
                for name in sorted(names):
                    item = here / name
                    if (
                        not name.startswith(".")
                        and item.suffix.lower() in SCAN_EXTENSIONS
                        and not item.is_symlink()
                    ):
                        add(item, item.relative_to(path))
    return files, problems


def fit_size(width: int, height: int, max_width: int | None, max_height: int | None):
    """Shrink to fit the limits, keeping the aspect ratio. Never enlarges."""
    scale = 1.0
    if max_width:
        scale = min(scale, max_width / width)
    if max_height:
        scale = min(scale, max_height / height)
    if scale >= 1.0:
        return width, height
    return max(1, round(width * scale)), max(1, round(height * scale))


def has_metadata(image: Image.Image) -> bool:
    """True if the file carries anything that stripping would remove."""
    if image.getexif():
        return True
    if any(k in image.info for k in ("exif", "xmp", "comment", "photoshop", XMP_KEY)):
        return True
    if getattr(image, "text", None):
        return True
    for marker, data in getattr(image, "applist", []):
        colour = marker == "APP2" and data.startswith(b"ICC_PROFILE")
        if marker not in ("APP0", "APP14") and not colour:
            return True
    return False


def _colour_space(mode: str) -> str:
    if mode == "CMYK":
        return "cmyk"
    return "gray" if mode in ("1", "L", "LA", "La") or mode.startswith("I") else "rgb"


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in ("RGBA", "RGBa", "LA", "La", "PA") or "transparency" in image.info


def _convert_mode(image: Image.Image, target: str) -> Image.Image:
    """Return ``image`` in a mode the target format can store."""
    if target != "PNG" and image.mode.startswith("I"):
        image = image.convert("I").point(lambda value: value / 256).convert("L")
    if target == "JPEG":
        if _has_alpha(image):
            rgba = image.convert("RGBA")
            flat = Image.new("RGB", rgba.size, "white")
            flat.paste(rgba, mask=rgba.getchannel("A"))
            return flat
        return image if image.mode in ("RGB", "L", "CMYK") else image.convert("RGB")
    if target == "WEBP":
        mode = "RGBA" if _has_alpha(image) else "RGB"
        return image if image.mode == mode else image.convert(mode)
    return image.convert("RGB") if image.mode in ("CMYK", "YCbCr", "LAB", "HSV") else image


def prepare(image: Image.Image, target: str, options: Options):
    """Rotate upright, resize and convert. Return ``(image, resized, icc_profile)``."""
    icc = image.info.get("icc_profile")
    space = _colour_space(image.mode)
    # Apply the camera's rotation flag before the flag itself gets stripped.
    upright = ImageOps.exif_transpose(image)
    size = fit_size(*upright.size, options.max_width, options.max_height)
    resized = size != upright.size
    if resized:
        if upright.mode in ("1", "P"):
            upright = upright.convert("RGBA" if _has_alpha(upright) else "RGB")
        upright = upright.resize(size, Image.Resampling.LANCZOS)
    converted = _convert_mode(upright, target)
    if _colour_space(converted.mode) != space:
        icc = None  # the profile describes a different colour space
    return converted, resized, icc


def encode(image: Image.Image, target: str, quality: int, icc, metadata: dict) -> bytes:
    """Encode to bytes. Only ``metadata`` and the colour profile are written."""
    clean = image.copy()
    clean.info = {k: v for k, v in image.info.items() if k == "transparency"}
    options = dict(metadata)
    if icc:
        options["icc_profile"] = icc
    if target == "JPEG":
        options.update(quality=quality, optimize=True, progressive=True)
    elif target == "WEBP":
        options.update(quality=quality)
    else:
        options.update(optimize=True)
    buffer = io.BytesIO()
    clean.save(buffer, format=target, **options)
    return buffer.getvalue()


def _metadata_to_keep(original: Image.Image, upright: Image.Image, target: str) -> dict:
    """Save() arguments that carry the source's metadata over to ``target``."""
    keep: dict = {}
    rotated = ImageOps.exif_transpose(original)  # has the rotation flag removed
    exif = rotated.info.get("exif")
    if not exif and rotated.getexif():
        exif = rotated.getexif().tobytes()
    if exif:
        keep["exif"] = exif
    xmp = rotated.info.get("xmp") or rotated.info.get(XMP_KEY)
    if target == "PNG":
        chunks = PngImagePlugin.PngInfo()
        text = dict(getattr(original, "text", {}))
        if xmp and XMP_KEY not in text:
            text[XMP_KEY] = xmp.decode("utf-8", "replace") if isinstance(xmp, bytes) else xmp
        for key, value in text.items():
            chunks.add_itxt(key, str(value))
        keep["pnginfo"] = chunks
    else:
        if xmp:
            keep["xmp"] = xmp.encode() if isinstance(xmp, str) else xmp
        if target == "JPEG" and original.info.get("comment"):
            keep["comment"] = original.info["comment"]
    return keep


def _encode_for(image, target, options: Options, icc, metadata):
    """Encode, lowering quality if needed to get under ``target_bytes``."""

    def at(quality: int) -> bytes:
        return encode(image, target, quality, icc, metadata)

    data = at(options.quality)
    limit = options.target_bytes
    if limit is None or len(data) <= limit:
        return data, ""
    if target == "PNG":
        return data, "target not reached: PNG is lossless, try --format webp or --max-width"
    floor = min(MIN_TARGET_QUALITY, options.quality)
    low, high, best = floor, options.quality - 1, None
    while low <= high:
        middle = (low + high) // 2
        attempt = at(middle)
        if len(attempt) <= limit:
            best, low = (attempt, middle), middle + 1
        else:
            high = middle - 1
    if best:
        return best[0], f"quality {best[1]} to meet target"
    return at(floor), f"target not reached at quality {floor}, try --max-width"


def _write(destination: Path, data: bytes, like: Path | None = None) -> None:
    """Write atomically; ``like`` passes its permissions and times on."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".imgshrink-{secrets.token_hex(6)}.tmp")
    try:
        with open(temporary, "xb") as handle:
            handle.write(data)
        if like is not None:
            info = like.stat()
            shutil.copymode(like, temporary)
            os.utime(temporary, ns=(info.st_atime_ns, info.st_mtime_ns))
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _identity(path: Path):
    info = path.stat()
    return info.st_dev, info.st_ino


class Processor:
    """Handles one run, remembering which names are taken."""

    def __init__(self, options: Options, output_dir: Path | None, sources):
        self.options = options
        self.output_dir = output_dir
        self.originals = {_identity(path) for path in sources}
        self.claimed: set[str] = set()

    def _free_name(self, wanted: Path) -> Path:
        """Avoid two sources of this run landing on one output name."""
        candidate, number = wanted, 1
        while str(candidate).lower() in self.claimed:
            number += 1
            candidate = wanted.with_name(f"{wanted.stem}-{number}{wanted.suffix}")
        return candidate

    def process(self, source: Path, relative: Path) -> Result:
        try:
            return self._process(source, relative)
        except Image.UnidentifiedImageError:
            if not HEIF_AVAILABLE and source.suffix.lower() in HEIF_EXTENSIONS:
                return Result(
                    source,
                    "failed",
                    note='HEIC/HEIF support requires the heic extra: '
                    'pip install "imgshrink[heic] @ git+https://github.com/Vasilis414/imgshrink.git"',
                )
            return Result(source, "failed", note="not an image, or damaged beyond reading")
        except Exception as error:  # noqa: BLE001 - one bad file must not stop the batch
            return Result(source, "failed", note=str(error) or type(error).__name__)

    def _process(self, source: Path, relative: Path) -> Result:
        options = self.options
        before = source.stat().st_size
        with Image.open(source) as image:
            found = "JPEG" if image.format == "MPO" else image.format
            if options.format is None and found not in OUTPUT_FORMATS:
                return Result(source, "skipped", note=f"{found}: pass --format to convert it")
            if image.format != "MPO" and getattr(image, "n_frames", 1) > 1:
                return Result(source, "skipped", note="animated or multi-page, left alone")
            if options.in_place and source.is_symlink():
                return Result(source, "skipped", note="symlink, not replaced in place")
            image.load()
            target = options.format or found
            name = relative
            if EXTENSIONS.get(relative.suffix.lower()) != target:
                name = relative.with_suffix(OUTPUT_FORMATS[target])

            if options.in_place:
                destination = source.with_name(name.name)
                taken = destination.name != source.name and (
                    destination.exists() or str(destination).lower() in self.claimed
                )
                if taken:
                    return Result(source, "skipped", note=f"{destination.name} already exists")
            else:
                destination = self._free_name(self.output_dir / name)
                if destination.exists():
                    if _identity(destination) in self.originals:
                        return Result(source, "skipped", note="would overwrite an original")
                    if not options.overwrite:
                        note = f"{destination} exists (use --overwrite)"
                        return Result(source, "skipped", note=note)

            prepared, resized, icc = prepare(image, target, options)
            metadata = (
                _metadata_to_keep(image, prepared, target) if options.keep_metadata else {}
            )
            data, note = _encode_for(prepared, target, options, icc, metadata)
            private = not options.keep_metadata and has_metadata(image)

        self.claimed.add(str(destination).lower())
        # Re-encoding that gains nothing and removes nothing only loses quality.
        if target == found and not resized and len(data) >= before and not private:
            if not options.in_place and not options.dry_run:
                _write(destination, source.read_bytes())
            kept = source if options.in_place else destination
            return Result(source, "kept", kept, before, before, "already small, not re-encoded")

        if not options.dry_run:
            _write(destination, data, like=source if options.in_place else None)
            if options.in_place and destination.name != source.name:
                source.unlink()
        return Result(source, "written", destination, before, len(data), note)
