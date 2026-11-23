# -*- mode: python ; coding: utf-8 -*-
# Compilar con:  pyinstaller --noconfirm --distpath . StreamRecorderStudio.spec
# (--distpath . deja el .exe junto a config.yaml y urls.txt)
from PyInstaller.utils.hooks import collect_all

datas = [('assets/app.ico', 'assets'), ('assets/app.png', 'assets')]
binaries = []
hiddenimports = [
    'main', 'web_panel',
    'core.config_manager', 'core.nvenc_worker', 'core.session_manager',
    'core.app_state', 'core.postprocess', 'core.system_utils', 'core.library', 'core.log_buffer',
    'platforms', 'platforms.base', 'platforms.chaturbate', 'platforms.stripchat',
    'platforms.amateurtv', 'platforms.camsoda',
    'yaml',
]
for pkg in ('aiohttp', 'webview', 'pystray', 'PIL'):
    tmp_ret = collect_all(pkg)
    datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['app_desktop.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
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
    name='StreamRecorderStudio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app.ico',
)
