# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[('tools/ffmpeg.exe', 'tools'),('tools/ffprobe.exe', 'tools')],
    datas=[
        ('assets/Steve_Encoder_icon.ico', 'assets'),
        ('terminal.qss', '.'),
        ('Sevastopol-Interface.ttf', '.'),
        ('licenses', 'licenses'),
        ('assets/Steve_Artwork.png', 'assets'),
        ('LICENSE', '.'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# QtGui's automatic plugin collection can pull in the GPL-only virtual
# keyboard. Steve Encoder uses native keyboard input and does not need it.
# Filter collected binaries/data as well as modules: module exclusions alone
# do not remove platforminputcontexts/qtvirtualkeyboardplugin.dll.
def is_virtual_keyboard(entry):
    return any("virtualkeyboard" in str(value).replace("\\", "/").lower()
               for value in entry[:2])


a.binaries = [entry for entry in a.binaries if not is_virtual_keyboard(entry)]
a.datas = [entry for entry in a.datas if not is_virtual_keyboard(entry)]
a.pure = [entry for entry in a.pure if not is_virtual_keyboard(entry)]

# This Windows Qt build imports the OS-provided icuuc.dll. PyInstaller can
# collect an incompatible copy from PATH, plus its versioned ICU data DLL.
def is_external_icu(entry):
    name = str(entry[0]).lower()
    return name == 'icuuc.dll' or (name.startswith('icudt') and name.endswith('.dll'))


a.binaries = [entry for entry in a.binaries if not is_external_icu(entry)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Steve Encoder',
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
    icon=['assets/Steve_Encoder_icon.ico'],
)

coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, name='Steve Encoder',
)
