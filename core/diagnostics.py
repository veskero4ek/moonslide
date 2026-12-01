import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from unittest.mock import patch
import psutil

from core.cleaner import Rule, TEMP
from core.gaming import PRESENTMON
from core.gpu import read_windows_name
from core.i18n import LANGUAGES, catalog, resolve
from core.paths import APP_ICON
from core.system import fallback_gpu
from pages import cleaner
from ui import overlay, theme


def wait_for(window, condition, message, timeout=16):
    deadline = time.monotonic() + timeout
    while True:
        window.update()
        if condition():
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(message)
        time.sleep(0.02)


def check_windows(window, fixture, result):
    wait_for(
        window,
        lambda: window.data is not None and window.monitor.hardware["source"] != "Initializing sensors...",
        "Overview received no monitoring data",
        timeout=30
    )
    result["overview"] = True
    result["hardware_source"] = window.monitor.hardware["source"]
    result["hardware_cpu_values"] = sum(value is not None for value in window.monitor.hardware["cpu"].values())
    result["hardware_gpus"] = len(window.monitor.hardware["gpus"])

    window.show_page("Processes")
    wait_for(window, lambda: bool(window.process_monitor.snapshot[1]), "No processes were enumerated")
    result["process_count"] = len(window.process_monitor.snapshot[1])

    window.show_page("Gaming")
    gaming = window.pages["Gaming"]
    gaming.toggle_overlay()
    wait_for(window, lambda: gaming.overlay.winfo_viewable(), "The gaming overlay did not open")
    result["gaming_overlay"] = True
    gaming.close_overlay()
    probe_pid = os.environ.get("MOONSLIDE_DIAGNOSTIC_TARGET_PID")
    if probe_pid:
        probe = psutil.Process(int(probe_pid))
        window.gaming_monitor.start(probe.name(), probe.pid, probe.create_time())
        try:
            wait_for(window, lambda: window.gaming_monitor.fps is not None,
                     f"No real frame sample received for PID {probe.pid}", timeout=15)
            result["fps_capture"] = {"pid": probe.pid, "fps": window.gaming_monitor.fps,
                                     "frames": window.gaming_monitor.received}
        finally:
            window.gaming_monitor.stop()

    window.show_page("Storage")
    wait_for(window, lambda: bool(window.storage_monitor.snapshot["volumes"]), "No drives were enumerated")
    result["drive_count"] = len(window.storage_monitor.snapshot["volumes"])
    storage = window.pages["Storage"]

    storage.open_analyzer()
    analyzer = storage.analyzer_window
    analyzer.path = str(fixture)
    analyzer.start_scan()
    wait_for(window, lambda: analyzer.result is not None and not analyzer.running, "Storage Analyzer did not finish")
    result["analyzed_files"] = analyzer.result["files"]

    storage.open_large_files()
    files = storage.large_files_window
    files.set_path(str(fixture))
    files.set_minimum("Custom")
    files.custom.insert(0, "0.001")
    files.start_scan()
    wait_for(window, lambda: files.timer is None and len(files.results) == 2, "Large Files Finder result mismatch")
    result["large_files"] = len(files.results)

    storage.open_duplicates()
    duplicates = storage.duplicate_window
    duplicates.add_path(str(fixture), False)
    duplicates.start_scan()
    wait_for(window, lambda: duplicates.job is None and len(duplicates.groups) == 1, "Duplicate Finder result mismatch")
    result["duplicate_groups"] = len(duplicates.groups)

    storage.open_cleaner()
    smart = storage.cleaner_window
    rules = (Rule("user_temp", str(fixture), TEMP, age=0),)
    with patch.object(cleaner, "windows_rules", return_value=rules):
        smart.start_scan()
        wait_for(window, lambda: smart.job is None and smart.scan_result is not None, "Smart Cleaner scan did not finish")
    if len(smart.scan_result.files) != 2 or smart.selected:
        raise RuntimeError("Smart Cleaner did not preserve the synthetic fixture and empty selection")
    result["cleaner_preview"] = len(smart.scan_result.files)

    window.show_page("Settings")
    for code in LANGUAGES:
        window.apply_language(code)
        if window.nav_buttons["Overview"].cget("text") != resolve("Overview") or not catalog(code):
            raise RuntimeError(f"Language did not load: {code}")
    result["languages"] = list(LANGUAGES)
    for name in theme.THEMES:
        window.apply_theme(name)
        window.update()
        if window.theme_name != name or window.palette != theme.make_palette(name):
            raise RuntimeError(f"Theme did not load: {name}")
    result["themes"] = list(theme.THEMES)
    result["saved_settings"] = theme.read_settings()


def run_diagnostics(create_window, report_path):
    result = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "icon": APP_ICON.is_file(),
        "profile": str(theme.CONFIG),
        "overlay_profile": str(overlay.CONFIG),
    }
    window = None
    ok = False
    try:
        result["gpu_probe"] = fallback_gpu()["name"]
        result["windows_display_controller"] = read_windows_name()
        help_result = subprocess.run(
            [str(PRESENTMON), "--help"], capture_output=True, timeout=8,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
        )
        help_text = help_result.stdout + help_result.stderr
        options = ("--process_name", "--v1_metrics", "--output_stdout", "--no_console_stats",
                   "--session_name", "--terminate_existing_session")
        missing = [option for option in options if option not in help_text]
        result["presentmon"] = {"exit_code": help_result.returncode, "missing_capture_options": missing}
        if help_result.returncode not in (0, 1) or "PresentMon " not in help_text or missing:
            raise RuntimeError(f"Bundled PresentMon did not report its options: {help_text[:300]}")
        callback_errors = []
        with tempfile.TemporaryDirectory(prefix="moonslide-diagnostics-") as directory:
            work = Path(directory)
            fixture = work / "fixture"
            fixture.mkdir()
            for name in ("first.tmp", "copy.tmp"):
                (fixture / name).write_bytes(b"MoonSlide diagnostic fixture" * 300)
            with patch.object(theme, "CONFIG", work / "settings.json"), patch.object(overlay, "CONFIG", work / "overlay.json"):
                window = create_window()
                window.report_callback_exception = lambda exc, value, trace: callback_errors.append(str(value))
                try:
                    check_windows(window, fixture, result)
                    result["tray"] = bool(window.tray.data)
                finally:
                    window.close_app()
                    window = None
        result["callback_errors"] = callback_errors
        ok = not callback_errors
    except Exception:
        result["error"] = traceback.format_exc()
    finally:
        if window is not None:
            window.close_app()
        with open(report_path, "x", encoding="utf-8") as output:
            json.dump(result, output, indent=2, ensure_ascii=False)
    return 0 if ok else 1
