# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['voiceprint_server_fixed.py'],
    pathex=[],
    binaries=[],
    datas=[('voiceprint_verifier.py', 'voiceprint_verifier.py'), ('voiceprint_protocol_svp.py', 'voiceprint_protocol_svp.py'), ('logger_config.py', 'logger_config.py'), ('audio_converter.py', 'audio_converter.py'), ('ffmpeg-master-latest-win64-gpl-shared\\bin\\ffmpeg.exe', 'ffmpeg.exe')],
    hiddenimports=[],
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
    name='SVPVerificationServer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
