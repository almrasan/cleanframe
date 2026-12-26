# PyInstaller build configuration for CleanFrame (Windows, one-folder build).
#
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1
#
# Set CLEANFRAME_WITH_AI=1 to bundle PyTorch for LaMa (adds ~1 GB). Without it
# the executable ships with OpenCV restoration only, and the UI reports LaMa
# as unavailable.
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
WITH_AI = os.environ.get("CLEANFRAME_WITH_AI") == "1"

datas = collect_data_files("imageio_ffmpeg", subdir="binaries")
excludes = ["tkinter", "matplotlib", "IPython", "pytest", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore"]
if not WITH_AI:
    excludes += ["torch", "torchvision"]

icon_file = ROOT / "packaging" / "cleanframe.ico"

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["PySide6.QtSvg"],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CleanFrame",
    console=False,
    icon=str(icon_file) if icon_file.exists() else None,
    version=str(ROOT / "packaging" / "version_info.txt"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CleanFrame", upx=False)
