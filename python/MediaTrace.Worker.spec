# PyInstaller specification for the private-v1 release worker. Run from python/.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata

root = Path(SPECPATH)
source_root = root / "src"
datas = []
binaries = []
hiddenimports = []
for package in ["yt_dlp", "streamlink", "playwright", "m3u8", "selectolax"]:
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas.extend(package_datas); binaries.extend(package_binaries); hiddenimports.extend(package_hidden)
for distribution in ["yt-dlp", "streamlink", "playwright", "m3u8", "pydantic", "pydantic-settings"]:
    datas.extend(copy_metadata(distribution))
analysis = Analysis(
    [str(source_root / "mediatrace_worker" / "__main__.py")],
    pathex=[str(source_root)], binaries=binaries, datas=datas,
    hiddenimports=sorted(set(hiddenimports)), hookspath=[], hooksconfig={},
    runtime_hooks=[str(root / "runtime_hooks" / "mediatrace_preimport.py")],
    excludes=["tkinter"], noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="MediaTrace.Worker", debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=True, disable_windowed_traceback=False)
collect = COLLECT(exe, analysis.binaries, analysis.datas, strip=False, upx=False, name="MediaTrace.Worker")
