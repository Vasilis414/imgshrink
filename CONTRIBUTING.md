# Contributing to imgshrink

Bug reports, questions, documentation fixes and code are all welcome.

New here? Start with an issue labelled
[good first issue](https://github.com/Vasilis414/imgshrink/labels/good%20first%20issue).

## Reporting a problem

Open an [issue](https://github.com/Vasilis414/imgshrink/issues) with the command you
ran, what you expected, what happened, and your operating system, Python and Pillow
versions. Only attach an image you are happy to make public.

## Development setup

```sh
git clone https://github.com/Vasilis414/imgshrink.git
cd imgshrink
python -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
python -m pip install -e ".[test]"
python -m pytest
```

Tests generate their own images, so there are no binary fixtures to add.

## Pull requests

- One topic per pull request, with a test for changed behaviour.
- Never change an original unless `--in-place` was given, and keep metadata
  stripping on by default.
- Stay compatible with Python 3.10 and Linux, macOS and Windows.
