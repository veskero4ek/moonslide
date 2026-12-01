import csv
import ctypes
import logging
import math
import os
import re
import subprocess
import sys
import threading
import uuid
from functools import lru_cache
from logging.handlers import RotatingFileHandler

from core.i18n import tr
from core.paths import BUNDLE_ROOT, profile_root


PRESENTMON = BUNDLE_ROOT / "libs/presentmon/PresentMon.exe"
LOG_DIR = profile_root() / "logs"
_log_lock = threading.Lock()


@lru_cache(maxsize=1)
def logger():
    with _log_lock:
        log = logging.getLogger("moonslide.fps")
        if not log.handlers:
            log.propagate = False
            log.setLevel(logging.INFO)
            try:
                LOG_DIR.mkdir(parents=True, exist_ok=True)
                handler = RotatingFileHandler(LOG_DIR / "gaming-fps.log", maxBytes=512_000,
                                              backupCount=2, encoding="utf-8")
                handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
                log.addHandler(handler)
            except OSError:
                log.addHandler(logging.NullHandler())
        return log


def capture_command(session, game="", pid=None):
    target = ["--process_id", str(pid)] if pid is not None else ["--process_name", game]
    return [str(PRESENTMON), *target, "--v1_metrics", "--output_stdout", "--no_console_stats",
            "--session_name", session]


def capture_error(lines, code=None):
    message = " ".join(lines).casefold()
    if any(fragment in message for fragment in ("access denied", "access is denied", "performance log users",
                                                 "requires either administrative privileges",
                                                 "privilege is not held")):
        return tr("ETW access denied. Run MoonSlide as administrator or use an account with ETW permission.")
    if any(fragment in message for fragment in ("already exists", "already running", "maximum number of",
                                                 "no more sessions", "insufficient system resources")):
        return tr("Windows could not allocate another ETW session. Close an unused capture and retry.")
    if code is not None and (code & 0xFFFFFFFF) in (0xC0000135, 0xC000007B, 0xC0000139):
        return tr("Windows could not load a PresentMon dependency (code {0}).", f"0x{code & 0xFFFFFFFF:08X}")
    return None


def launch_error(error):
    code = getattr(error, "winerror", None)
    if code in (5, 740):
        return tr("Windows denied launching PresentMon (error {0}). Check your Windows permissions.", code)
    if code in (126, 193):
        return tr("Windows could not load PresentMon or a dependency (error {0}).", code)
    return tr("Capture error: {0}", str(error))


class FrameCSV:
    def __init__(self):
        self.columns = None
        self.unrecognized_header = False
        self.invalid = 0

    def feed(self, line):
        try:
            values = next(csv.reader([line]))
        except (csv.Error, StopIteration):
            return None
        names = (
            {re.sub(r"[^a-z0-9]", "", value.casefold()): index for index, value in enumerate(values)}
            if "process" in line.casefold() else {}
        )
        if "processid" in names:
            timing = next((name for name in ("msbetweenpresents", "cpuframetime") if name in names), None)
            if timing:
                self.columns = names["processid"], names.get("swapchainaddress"), names[timing]
                self.unrecognized_header = False
            else:
                self.unrecognized_header = True
            return None
        if self.columns is None:
            return None
        pid_index, chain_index, timing_index = self.columns
        try:
            pid = int(values[pid_index])
            chain = values[chain_index] if chain_index is not None else ""
            milliseconds = float(values[timing_index])
            if pid > 0 and math.isfinite(milliseconds) and milliseconds > 0:
                return (pid, chain), milliseconds
        except (ValueError, IndexError):
            pass
        self.invalid += 1
        return None


def diagnose(game, pid):
    log = logger()
    elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
    report = [
        ("PresentMon path", str(PRESENTMON)),
        ("Packaged application", tr("Yes" if getattr(sys, "frozen", False) else "No")),
        ("Administrator token", tr("Yes" if elevated else "No")),
        ("Selected game", f"{game} (PID {pid})" if pid else tr("Select a running game process to test frames.")),
    ]
    log.info("Diagnostic start frozen=%s bundle=%s elevated=%s game=%r pid=%s",
             getattr(sys, "frozen", False), BUNDLE_ROOT, elevated, game, pid)
    if not PRESENTMON.is_file():
        return report + [("Result", tr("PresentMon not installed"))]
    options = dict(capture_output=True, encoding="utf-8-sig", errors="replace",
                   creationflags=subprocess.CREATE_NO_WINDOW, cwd=PRESENTMON.parent)
    try:
        help_result = subprocess.run([str(PRESENTMON), "--help"], timeout=7, **options)
        version = re.search(r"\bPresentMon\s+v?(\d[\w.-]*)", help_result.stdout + help_result.stderr)
        report.append(("PresentMon version", version[1] if version else tr("N/A")))
        if not version:
            failure = capture_error([help_result.stderr], help_result.returncode)
            message = failure or tr("PresentMon did not report a version (code {0}).", help_result.returncode)
            log.error("Version probe exit=%s stderr=%r", help_result.returncode, help_result.stderr[:1000])
            return report + [("Result", message)]
        session = "MoonSlide-Diagnostics-" + uuid.uuid4().hex
        try:
            result = subprocess.run(
                capture_command(session, pid=pid or os.getpid()) + ["--timed", "5", "--terminate_after_timed"],
                timeout=12, **options
            )
        except subprocess.TimeoutExpired:
            subprocess.run([str(PRESENTMON), "--session_name", session, "--terminate_existing_session"],
                           timeout=4, **options)
            raise
        parser = FrameCSV()
        frames = sum(parser.feed(line) is not None for line in result.stdout.splitlines())
        log.info("Diagnostic session=%s exit=%s header=%s frames=%s stderr=%r",
                 session, result.returncode, bool(parser.columns), frames, result.stderr[:2000])
        report.extend([
            ("Windows ETW", tr("Trace session succeeded") if result.returncode == 0 else
             capture_error([result.stderr, result.stdout[:1000]], result.returncode) or
             tr("Capture stopped (code {0})", result.returncode)),
            ("CSV header", tr("Yes" if parser.columns else "No")),
            ("Frames received", frames),
        ])
        if result.returncode == 0 and pid and not frames:
            report.append(("Result", tr("No frames from the selected PID. Keep the game rendering and check the selected process.")))
        return report
    except OSError as error:
        log.exception("Diagnostic could not launch PresentMon")
        return report + [("Result", launch_error(error))]
    except subprocess.SubprocessError as error:
        log.exception("Diagnostic failed")
        return report + [("Result", tr("Capture error: {0}", str(error)))]
