import os
import sys

from core.paths import settings_path


if "--purge-profile" not in sys.argv and (sys.stdout is None or sys.stderr is None):
    directory = settings_path("settings.json").parent.parent / "logs"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "MoonSlide.log"
        stream = path.open("a", encoding="utf-8", errors="backslashreplace", buffering=1)
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
