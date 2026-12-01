import ctypes
import os
import subprocess
import sys
import threading


_spawn_lock = threading.Lock()


def start_external(args, **options):
    """Keep PyInstaller's private DLL search directory out of external children."""
    bundle = getattr(sys, "_MEIPASS", None)
    if os.name != "nt" or bundle is None:
        return subprocess.Popen(args, **options)

    with _spawn_lock:
        set_directory = ctypes.windll.kernel32.SetDllDirectoryW
        set_directory.argtypes = [ctypes.c_wchar_p]
        set_directory.restype = ctypes.c_int
        if not set_directory(None):
            raise ctypes.WinError()
        try:
            return subprocess.Popen(args, **options)
        finally:
            set_directory(bundle)


def capture_external(args, *, timeout, **options):
    with start_external(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
        return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
