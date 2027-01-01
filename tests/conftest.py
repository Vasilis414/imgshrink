import random

import pytest
from PIL import Image


def noise(size=(200, 120), mode="RGB", seed=1):
    """A compressible-but-not-trivial picture: blocks of random colour."""
    rng = random.Random(seed)
    small = (max(1, size[0] // 4), max(1, size[1] // 4))
    bands = len(Image.new(mode, (1, 1)).getbands())
    data = bytes(rng.randrange(256) for _ in range(small[0] * small[1] * bands))
    return Image.frombytes(mode, small, data).resize(size, Image.Resampling.BICUBIC)


@pytest.fixture
def make(tmp_path, monkeypatch):
    """Create an image under a temporary working directory and return its path."""
    monkeypatch.chdir(tmp_path)

    def create(name="a.jpg", size=(200, 120), mode="RGB", **save):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        noise(size, mode).save(path, **save)
        return path

    return create
