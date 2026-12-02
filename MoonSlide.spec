from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)
from runpy import run_path


root = Path(SPECPATH).resolve()
version = run_path(str(root / "core" / "version.py"))["VERSION"]
version_tuple = (*map(int, version.split(".")), 0)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=version_tuple, prodvers=version_tuple),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "MoonSlide Monitor"),
            StringStruct("FileVersion", version),
            StringStruct("ProductName", "MoonSlide Monitor"),
            StringStruct("ProductVersion", version),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)
icon = root / "assets" / "Moonslidemonitor.ico"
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
    version=version_info,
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
