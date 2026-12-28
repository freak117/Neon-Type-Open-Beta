# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
from pathlib import Path
REPO = Path(SPECPATH).parent
APP = REPO / 'app'

datas = [(str(APP / name), '.') for name in ('model_catalog.json', 'runtime_catalog.json', 'app.ico', 'app.png', 'update_config.json', 'release_version.txt')]
datas += [(str(REPO.parent / 'updaterdist' / 'NeonTypeUpdater.exe'), '.')]
datas += [(str(APP / name), 'workers') for name in ('lama_worker.py', 'ai_worker.py', 'adaptive_worker.py')]
vendor = APP / 'adaptive_vendor'
datas += [(str(f),str(Path('workers/adaptive_vendor')/f.relative_to(vendor).parent)) for f in vendor.rglob('*') if f.is_file() and f.suffix in ('.py','.txt','.typed') and '__pycache__' not in f.parts]
binaries = []
hiddenimports = []
tmp_ret = collect_all('rapidocr')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('onnxruntime')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
datas = [(f,d) for f,d in datas if not f.lower().endswith(('.onnx','.pt','.safetensors','.pth','.gguf','.tflite'))]


a = Analysis(
    [str(REPO / 'manga_studio.py')],
    pathex=[str(REPO), str(APP)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'pytest', 'IPython'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='NeonType',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(APP / 'app.ico'),
    version=str(Path(SPECPATH) / 'version_info.txt'),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='NeonType',
)
