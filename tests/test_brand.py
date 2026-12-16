"""Brand images shipped with the integration and pictures used by the README."""

from __future__ import annotations

import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
BRAND = ROOT / "custom_components" / "mysmartwindow" / "brand"
RAW_MAIN = (
    "https://raw.githubusercontent.com/mysmartwindow-official/"
    "mysmartwindow-homeassistant/main/"
)


def png_size(path: Path) -> tuple[int, int]:
    """Return (width, height) of a PNG file from its header."""
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    return struct.unpack(">II", header[16:24])


@pytest.mark.parametrize(
    ("name", "size"),
    [("icon.png", 256), ("icon@2x.png", 512)],
)
def test_icons_are_square_with_the_expected_size(name: str, size: int) -> None:
    """Icons are 256 px and 512 px squares."""
    assert png_size(BRAND / name) == (size, size)


@pytest.mark.parametrize(
    ("name", "height"),
    [
        ("logo.png", 128),
        ("dark_logo.png", 128),
        ("logo@2x.png", 256),
        ("dark_logo@2x.png", 256),
    ],
)
def test_logos_are_landscape_with_the_expected_height(name: str, height: int) -> None:
    """Logos are landscape; the shortest side is 128 px (256 px at 2x)."""
    width, real_height = png_size(BRAND / name)
    assert real_height == height
    assert width > real_height


def test_readme_pictures_exist_in_the_repository() -> None:
    """Every picture the README loads from this repository is in it."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    paths = re.findall(re.escape(RAW_MAIN) + r'([^"\s)]+)', readme)
    assert paths, "the README no longer shows the device pictures"
    for path in paths:
        assert (ROOT / path).is_file(), f"README picture not found: {path}"
        png_size(ROOT / path)
