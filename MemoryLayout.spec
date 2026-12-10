# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
from pathlib import Path
from PySide6.QtCore import QLibraryInfo

heif_data, heif_bins, heif_hidden = collect_all('pillow_heif')
translations = Path(QLibraryInfo.path(QLibraryInfo.TranslationsPath))
qt_data = [(str(path), 'PySide6/translations') for path in translations.glob('qtbase_zh_CN.qm')]
a = Analysis(['main.py'], pathex=[], binaries=heif_bins, datas=heif_data + qt_data,
             hiddenimports=heif_hidden + ['PIL.ImageCms', 'PIL.ImageQt'],
             hookspath=[], hooksconfig={}, runtime_hooks=[],
             excludes=['pytest', 'psutil', 'tkinter', 'PySide6.QtNetwork', 'PySide6.QtQml', 'PySide6.QtQuick'],
             noarchive=False)
# Qt6Core on Windows imports the OS-provided ICU interface (unversioned
# ucnv_open etc.). PyInstaller can accidentally collect Poppler's unrelated
# icuuc.dll from PATH; that DLL exports ICU 78 symbols instead and breaks
# QtCore.pyd at process startup. Keep the Windows system DLL resolution.
a.binaries = [entry for entry in a.binaries
              if Path(entry[0]).name.lower() not in {'icuuc.dll', 'icudt78.dll'}]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='MemoryLayout',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False)
debug_exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='MemoryLayoutDebug',
                debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=True)
coll = COLLECT(exe, debug_exe, a.binaries, a.datas, strip=False, upx=False, name='MemoryLayout')
