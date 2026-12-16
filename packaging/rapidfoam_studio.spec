# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for RapidFOAM Studio (--onedir, windowed / no console).

Build from repo root:
    pyinstaller --clean --noconfirm packaging/rapidfoam_studio.spec
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
PUBLISHER = "Tadtapong Chuenchumsaeng"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
from rapidfoam import __version__ as APP_VERSION  # noqa: E402

win_version_info = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    _nums = [int(p) for p in re.findall(r"\d+", APP_VERSION)[:4]]
    while len(_nums) < 4:
        _nums.append(0)
    _ver_tuple = tuple(_nums)
    win_version_info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=_ver_tuple,
            prodvers=_ver_tuple,
            mask=0x3F,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", PUBLISHER),
                            StringStruct("FileDescription", "RapidFOAM Studio"),
                            StringStruct("FileVersion", APP_VERSION),
                            StringStruct("InternalName", "RapidFOAM-Studio"),
                            StringStruct("LegalCopyright", f"Copyright (c) {PUBLISHER}"),
                            StringStruct("OriginalFilename", "RapidFOAM-Studio.exe"),
                            StringStruct("ProductName", "RapidFOAM Studio"),
                            StringStruct("ProductVersion", APP_VERSION),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )

datas = [
    (str(SRC / "rapidfoam" / "web" / "static"), "rapidfoam/web/static"),
    (str(SRC / "rapidfoam" / "runtime"), "rapidfoam/runtime"),
    (str(ROOT / "configs" / "config.json"), "defaults/configs"),
]

hiddenimports = [
    "rapidfoam.web.app",
    "rapidfoam.web.desktop",
    "rapidfoam.web.state",
    "rapidfoam.web.schemas",
    "rapidfoam.web.ssh_client",
    "rapidfoam.web.routers.app_meta",
    "rapidfoam.web.routers.case",
    "rapidfoam.web.routers.cases",
    "rapidfoam.web.routers.cluster",
    "rapidfoam.web.routers.config",
    "rapidfoam.web.routers.stl",
    "rapidfoam.web.routers.telemetry",
    "rapidfoam.web.services.downloads",
    "rapidfoam.web.services.geometry",
    "rapidfoam.web.services.slurm",
    "rapidfoam.web.services.telemetry",
    "rapidfoam.web.services.updater",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "multipart",
    "python_multipart",
]

for pkg in ("uvicorn", "fastapi", "starlette", "paramiko", "invoke", "cryptography", "nacl", "bcrypt", "webview", "velopack"):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass

for pkg in ("webview", "velopack"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

icon_file = ROOT / "packaging" / ("icon.ico" if sys.platform == "win32" else "icon.png")
icon_arg = str(icon_file) if icon_file.is_file() else None

binaries = []
# Python 3.15+ abi3t wheels (cryptography, bcrypt) link against abi3t-compat/python3t.dll,
# which PyInstaller does not yet search automatically.
_py3t = Path(sys.base_prefix) / "abi3t-compat" / "python3t.dll"
if _py3t.is_file():
    binaries.append((str(_py3t), "."))

a = Analysis(
    [str(SRC / "rapidfoam" / "web" / "desktop.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "tkinter", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RapidFOAM-Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_arg,
    version=win_version_info,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RapidFOAM-Studio",
)
