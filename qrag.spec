# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for standalone qrag executable.

Builds ``dist/qrag.exe`` (Windows) or ``dist/qrag`` (POSIX) with the
multi-resolution QRAG icon (``assets/qrag.ico``) embedded.

Usage:
    pyinstaller --noconfirm qrag.spec
"""
from __future__ import annotations

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH)
ICON_PATH = ROOT / "assets" / "qrag.ico"

datas: list[tuple[str, str]] = [
    (str(ROOT / "src" / "qrag" / "SKILL_qrag.md"), "qrag"),
]

# Include the bundled embedding model if it has been downloaded locally.
bundled_model_dir = ROOT / "src" / "qrag" / "models" / "all-MiniLM-L6-v2"
if bundled_model_dir.is_dir():
    datas.append((str(bundled_model_dir), "qrag/models/all-MiniLM-L6-v2"))

binaries: list[tuple[str, str]] = []
for pkg in ("sqlite_vec", "onnxruntime"):
    try:
        binaries += collect_dynamic_libs(pkg)
        datas += collect_data_files(pkg)
    except Exception:
        pass

hiddenimports = [
    "qrag",
    "qrag.api",
    "qrag.cli",
    "qrag.config",
    "qrag.database",
    "qrag.embedder",
    "qrag.explore",
    "qrag.github_distribution",
    "qrag.mcp_server",
    "qrag.registers",
    "qrag.zip_distribution",
    "sqlite_vec",
    "onnxruntime",
    "tokenizers",
    "truststore",
]

a = Analysis(
    [str(ROOT / "src" / "qrag" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="qrag",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_PATH),
)
