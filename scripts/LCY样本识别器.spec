# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

hiddenimports = ['app.main']
hiddenimports += collect_submodules('uvicorn')
hiddenimports += collect_submodules('webview')


a = Analysis(
    [str(ROOT / 'backend' / 'run.py')],
    pathex=[str(ROOT / 'backend')],
    binaries=[],
    datas=[(str(ROOT / 'frontend' / 'dist'), 'frontend_dist')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    exclude_binaries=False,
    name='LCY样本识别器',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(ROOT / 'assets' / 'app.ico') if (ROOT / 'assets' / 'app.ico').is_file() else None,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
