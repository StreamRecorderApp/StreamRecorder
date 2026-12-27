# -*- mode: python ; coding: utf-8 -*-
# Motor sin ventana para la app Tauri:  python -m PyInstaller --noconfirm --distpath dist StreamRecorderEngine.spec
import sys
from PyInstaller.utils.hooks import collect_all

datas, binaries = [], []
hiddenimports = [
    'main', 'web_panel', 'api',
    'core.config_manager', 'core.nvenc_worker', 'core.session_manager', 'core.app_state',
    'core.postprocess', 'core.system_utils', 'core.library', 'core.log_buffer', 'core.winproc',
    'core.filenames', 'core.auto_tags',
    'platforms', 'platforms.base', 'platforms.chaturbate', 'platforms.stripchat',
    'platforms.amateurtv', 'platforms.camsoda', 'yaml',
]
tmp = collect_all('aiohttp')
datas += tmp[0]; binaries += tmp[1]; hiddenimports += tmp[2]
# curl_cffi trae libcurl estático en su extensión: hay que recoger sus binarios/datos
tmp = collect_all('curl_cffi')
datas += tmp[0]; binaries += tmp[1]; hiddenimports += tmp[2]
# ...y certifi, porque curl_cffi toma de ahí el almacén de certificados TLS
tmp = collect_all('certifi')
datas += tmp[0]; binaries += tmp[1]; hiddenimports += tmp[2]
# Catálogos de idiomas del motor (core/locales/*.json): se añaden sin tocar el código
datas += [('core/locales', 'core/locales')]

a = Analysis(['engine.py'], pathex=['.'], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=['webview', 'pystray', 'PIL', 'tkinter'], noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='StreamRecorderEngine', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=True, runtime_tmpdir=None,
          console=False, disable_windowed_traceback=False,
          icon='assets/app.ico' if sys.platform == 'win32' else None)
