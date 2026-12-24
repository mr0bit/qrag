"""Verification tests for QRAG icon assets, markdown links, and .exe build config."""
from __future__ import annotations

import re
import struct
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PNG_ICON = REPO_ROOT / "assets" / "qrag-icon.png"
ICO_ICON = REPO_ROOT / "assets" / "qrag.ico"
PYINSTALLER_SPEC = REPO_ROOT / "qrag.spec"

REQUIRED_ICO_SIZES = {16, 24, 32, 48, 64, 128, 256}


def _read_png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", (
        f"{path} is not a valid PNG file (check .gitattributes / Git LFS)"
    )
    assert data[12:16] == b"IHDR", f"{path} missing IHDR chunk"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _read_ico_sizes(path: Path) -> list[tuple[int, int]]:
    data = path.read_bytes()
    assert len(data) >= 6, f"{path} is too small to be a valid ICO file"
    reserved, img_type, count = struct.unpack_from("<HHH", data, 0)
    assert reserved == 0, f"Unexpected ICO reserved header: {reserved}"
    assert img_type == 1, f"Expected ICO type 1, got {img_type}"
    assert count > 0, "ICO contains no image entries"

    sizes: list[tuple[int, int]] = []
    for idx in range(count):
        w, h, _colors, _res, _planes, _bpp, byte_len, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + idx * 16
        )
        w = 256 if w == 0 else w
        h = 256 if h == 0 else h
        assert offset + byte_len <= len(data), f"ICO entry {idx} exceeds file size"
        sizes.append((w, h))
    return sizes


def test_png_icon_is_valid_square():
    assert PNG_ICON.is_file(), f"Missing PNG icon at {PNG_ICON}"
    width, height = _read_png_dimensions(PNG_ICON)
    assert width == height, f"PNG icon must be 1:1 square, got {width}x{height}"
    assert width >= 256, f"PNG icon should be at least 256x256, got {width}x{height}"


def test_ico_contains_all_standard_resolutions():
    assert ICO_ICON.is_file(), f"Missing ICO icon at {ICO_ICON}"
    sizes = _read_ico_sizes(ICO_ICON)
    for w, h in sizes:
        assert w == h, f"Non-square ICO frame found: {w}x{h}"
    present = {w for w, _ in sizes}
    missing = REQUIRED_ICO_SIZES - present
    assert not missing, f"ICO missing required resolutions: {sorted(missing)}"


def test_markdown_icon_links_are_valid():
    docs_to_check = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "docs" / "quickstart.md",
    ]
    img_src_re = re.compile(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']', re.IGNORECASE)
    md_img_re = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")

    for md_path in docs_to_check:
        text = md_path.read_text(encoding="utf-8")
        refs = img_src_re.findall(text) + md_img_re.findall(text)
        local_refs = [r for r in refs if not r.startswith(("http://", "https://"))]
        assert local_refs, f"{md_path.relative_to(REPO_ROOT)} has no local icon reference"
        for ref in local_refs:
            target = (md_path.parent / ref).resolve()
            assert target.is_file(), (
                f"Broken image link {ref!r} in {md_path.relative_to(REPO_ROOT)}"
            )
            assert target == PNG_ICON.resolve(), (
                f"Expected {md_path.relative_to(REPO_ROOT)} to reference {PNG_ICON.name}, "
                f"got {ref!r}"
            )


def test_pyinstaller_spec_references_ico():
    assert PYINSTALLER_SPEC.is_file(), f"Missing PyInstaller spec at {PYINSTALLER_SPEC}"
    content = PYINSTALLER_SPEC.read_text(encoding="utf-8")
    assert "qrag.ico" in content, "qrag.spec must reference assets/qrag.ico"
    assert "icon=" in content, "qrag.spec EXE() must configure icon="
    assert ICO_ICON.is_file()
