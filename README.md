# imgshrink

[![CI](https://github.com/Vasilis414/imgshrink/actions/workflows/ci.yml/badge.svg)](https://github.com/Vasilis414/imgshrink/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Batch compress, resize and convert images on your own machine.** No upload
limits, no sending your photos to a website, no touching the originals. GPS
location and other metadata are removed unless you ask to keep them.

```console
$ imgshrink photos --max-width 1920 --format webp
photos/beach.jpg -> shrunk/beach.webp  7.0 MB -> 126.2 KB (98.2% saved)
failed: photos/broken.jpg: not an image, or damaged beyond reading
photos/dinner.jpg -> shrunk/dinner.webp  2.6 MB -> 166.0 KB (93.9% saved)
photos/screenshot.png -> shrunk/screenshot.webp  2.1 MB -> 63.8 KB (97.1% saved)
Total: 3 file(s), 11.7 MB -> 356.0 KB (97.0% saved), 1 failed
```

That run used generated test images, which compress unusually well. Use
`--dry-run` to see what your own files would save.

## Install

```sh
pip install git+https://github.com/Vasilis414/imgshrink.git
```

[pipx](https://pipx.pypa.io/) works too:
`pipx install git+https://github.com/Vasilis414/imgshrink.git`.

For HEIC/HEIF photos (e.g. from an iPhone), install the optional `heic` extra:

```sh
pip install "imgshrink[heic] @ git+https://github.com/Vasilis414/imgshrink.git"
```

It is not on PyPI yet (coming).

## Usage

```sh
imgshrink photo.jpg                        # -> shrunk/photo.jpg
imgshrink photos -r                        # a whole tree, same layout in shrunk/
imgshrink photos -o web -q 70              # choose folder and quality
imgshrink *.png --format webp              # convert
imgshrink photo.jpg --max-width 1600       # resize, keeping the shape
imgshrink photo.jpg --target-kb 200        # aim for an upload limit
imgshrink photos -r --dry-run              # report savings, write nothing
imgshrink photos -r --in-place             # replace the originals
```

## Options

| Option | Effect |
| --- | --- |
| `-o`, `--output DIR` | Where results go (default `./shrunk/`) |
| `--in-place` | Replace the original files |
| `-r`, `--recursive` | Include subdirectories |
| `-q`, `--quality 1-100` | JPEG/WebP quality (default 80) |
| `--max-width PX`, `--max-height PX` | Shrink to fit; never enlarges |
| `-f`, `--format webp\|jpeg\|png` | Convert (default: keep the format) |
| `--target-kb KB` | Lower quality (not below 10) until the file fits; 1 KB = 1024 bytes |
| `--keep-metadata` | Keep EXIF (including GPS), XMP and text fields |
| `--overwrite` | Replace files already in the output directory |
| `-n`, `--dry-run` | Show sizes and savings only |

Reads JPEG, PNG and WebP. BMP, TIFF and GIF are converted when you pass `--format`.
With the optional `heic` extra installed, HEIC and HEIF files are also read and
included in directory scans. They are input-only, so choose an output format:

```sh
imgshrink photos -r --format webp
```

Without the extra, directory scans ignore HEIC/HEIF files.

Exit code is 0 if anything succeeded (failures are listed), 1 if every file
failed or no images were found, and 2 for bad arguments.

## Safety notes

- Originals are only replaced with `--in-place`. It cannot be undone, so try
  `--dry-run` first and keep a backup of photos you care about.
- Existing files in the output directory are skipped unless you pass `--overwrite`,
  and an input file is never used as another file's output.
- With `--in-place --format`, the old file is deleted only after the new one is
  written, and an unrelated file with the new name is never replaced.
- Metadata is removed by default. The colour profile is kept so colours stay
  right, and the camera's rotation is applied to the pixels.
- Animated and multi-page images are skipped, not flattened. iPhone multi-picture
  JPEGs keep only the main photo (no depth or gain map).
- JPEG and WebP compression loses some detail, and transparency becomes white in
  JPEG. PNG is lossless, so `--quality` does not affect it.
- If re-encoding would not make a file smaller (and there is nothing to strip,
  resize or convert), it is copied or left as it is.
- Directory scans ignore hidden files and symlinks.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © 2027 Vasilis Papaspyrou
