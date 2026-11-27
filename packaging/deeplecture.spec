# -*- mode: python ; coding: utf-8 -*-
"""打出当前系统的 DeepLecture 目录包。macOS 再包成 .app。"""

import sys
from pathlib import Path

root = Path(SPECPATH).resolve().parent
block_cipher = None

a = Analysis(
    [str(root / "app" / "desktop.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "app" / "web" / "static"), "app/web/static")],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "yt_dlp",
        "multipart",
        "app.main",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DeepLecture",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="DeepLecture",
)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="DeepLecture.app",
        bundle_identifier="study.deeplecture",
    )
