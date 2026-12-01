from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata


root = Path(SPECPATH).resolve()
icon = root / "assets" / "monitor.ico"
datas = collect_data_files("customtkinter") + [
    (str(icon), "assets"),
    (str(root / "locales"), "locales"),
    (str(root / "libs"), "libs"),
    (str(root / "THIRD-PARTY-NOTICES.md"), "licenses"),
    (str(Path(sys.base_prefix) / "LICENSE.txt"), "licenses/CPython"),
]
for package in ("customtkinter", "darkdetect", "psutil", "pythonnet", "clr-loader", "cffi",
                "pycparser", "packaging", "pyinstaller", "pillow"):
    datas += copy_metadata(package)

analysis = Analysis(
    [str(root / "app.py")],
    pathex=[str(root)],
    binaries=collect_dynamic_libs("pythonnet"),
    datas=datas,
    hiddenimports=["clr", "pythonnet", "clr_loader"],
    runtime_hooks=[str(root / "windows_bootstrap.py")],
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="MoonSlide",
    console=False,
    icon=str(icon),
    contents_directory="_internal",
    upx=False,
)
bundle = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    name="MoonSlide",
    upx=False,
)
