# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the GTA 6 Low-End Windows executable."""

from PyInstaller.utils.hooks import collect_all

# Scene shader files (GLSL 1.20) must ship inside the EXE; without them the game falls back to classic lights.
datas = [("vice_city/render/shaders", "vice_city/render/shaders")]
binaries = []
hiddenimports = []

for package in ("panda3d", "direct", "gltf", "simplepbr"):
    try:
        package_datas, package_binaries, package_hidden = collect_all(package)
    except Exception:
        continue
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas + [("assets", "assets")],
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
    name="GTA6LowEnd",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
