import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))
APP_ICON = BUNDLE_ROOT / "assets" / "Moonslidemonitor.ico"


def profile_root():
    profile = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return profile / "MoonSlide"


def settings_path(filename):
    if getattr(sys, "frozen", False):
        return profile_root() / "config" / filename
    return PROJECT_ROOT / "config" / filename
