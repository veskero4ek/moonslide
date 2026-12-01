import ctypes
import os
import re
import subprocess
import sys
import time
import winreg
from ctypes import wintypes
from pathlib import Path

import psutil

from core.fps_probe import PRESENTMON, logger
from core.game_artwork import cover_cache
from core.large_files import checked_directory, is_link
from core.paths import BUNDLE_ROOT, profile_root
from core.sensors import HardwareSensors


def install_report(path):
    results = [f"Python Runtime: {sys.version.split()[0]} ({'bundled' if getattr(sys, 'frozen', False) else 'source'})"]
    results.append(f"Windows token: {'administrator' if ctypes.windll.shell32.IsUserAnAdmin() else 'standard user'}")
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full") as key:
            results.append(f".NET Framework: Release {winreg.QueryValueEx(key, 'Release')[0]}")
    except OSError as error:
        results.append(f".NET Framework: {error}")
    try:
        status = psutil.win_service_get("PawnIO").status()
        results.append(f"PawnIO: service {status}. Sensor access depends on the Windows token and hardware support.")
    except psutil.NoSuchProcess:
        results.append("PawnIO: service not registered. Driver-dependent sensors may be unavailable.")
    except (OSError, psutil.AccessDenied) as error:
        results.append(f"PawnIO: service status could not be read ({error}).")
    try:
        result = subprocess.run([str(PRESENTMON), "--help"], cwd=PRESENTMON.parent, capture_output=True,
                                text=True, errors="replace", timeout=7, creationflags=subprocess.CREATE_NO_WINDOW)
        banner = next((line for line in (result.stdout + result.stderr).splitlines()
                       if re.match(r"PresentMon\s+\d", line)), None)
        results.append(f"PresentMon: {banner or f'could not start (exit {result.returncode})'}")
    except (OSError, subprocess.SubprocessError) as error:
        results.append(f"PresentMon: {error}")
    sensors = None
    try:
        sensors = HardwareSensors()
        sensors.read_all()
        time.sleep(0.25)
        devices = sensors.read_all()
        from core.system import cpu_topology, get_cpu_name, read_cpu, read_gpu
        physical, logical = cpu_topology()
        results.append(f"Python.NET and LibreHardwareMonitor: loaded, {len(devices)} hardware entries")
        runtime = BUNDLE_ROOT / "VCRUNTIME140.dll"
        results.append(f"Visual C++ runtime: {'application-local DLLs' if runtime.is_file() else 'system or source runtime'}")
        results.append(f"CPU: {get_cpu_name()}, {physical} physical / {logical} active logical processors exposed by Windows")
        for device in devices:
            if device["type"] == "Cpu":
                values = read_cpu(device)
                results.append(f"CPU package temperature: {values['temperature']} C; package power: {values['power']} W"
                               .replace("None C", "unavailable").replace("None W", "unavailable"))
            if device["type"].startswith("Gpu"):
                hotspot = read_gpu(device)["hotspot"]
                results.append(f"GPU Hotspot ({device['name']}): {str(hotspot) + ' C' if hotspot is not None else 'unavailable'}")
    except Exception as error:
        results.append(f"Python.NET or LibreHardwareMonitor: {error}")
        logger().exception("Installer hardware probe failed")
    finally:
        if sensors is not None:
            try:
                sensors.close()
            except Exception:
                logger().exception("Could not close the install sensor check")
    Path(path).write_text("\n".join(results) + "\n", encoding="utf-8-sig")


def launch_uninstaller():
    root = Path(sys.executable).resolve().parent
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\MoonSlide.Monitor_is1"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                        winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
        command = winreg.QueryValueEx(key, "UninstallString")[0]
    match = re.fullmatch(r'"([^"]+)"', command.strip())
    target = Path(match[1]) if match else Path(command.strip())
    if target.resolve().parent != root or not re.fullmatch(r"unins\d+\.exe", target.name, re.IGNORECASE):
        raise OSError("The registered MoonSlide uninstaller is outside the installation directory.")
    if sys.argv[1:]:
        subprocess.Popen([str(target), *sys.argv[1:]], cwd=root)
    else:
        os.startfile(target)


def close_installed():
    own_image = Path(sys.executable).resolve()
    targets = [
        process for process in psutil.process_iter(["exe"])
        if process.pid != os.getpid() and process.info["exe"]
        and Path(process.info["exe"]).resolve() == own_image
    ]
    if not targets:
        return True

    user = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetWindow.restype = wintypes.HWND
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    ids = {process.pid for process in targets}
    posted = set()

    @callback_type
    def request_close(handle, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value in ids and handle not in posted and not user.GetWindow(handle, 4):
            name = ctypes.create_unicode_buffer(64)
            user.GetClassNameW(handle, name, len(name))
            if name.value == "TkTopLevel" and user.PostMessageW(handle, 0x10, 0, 0):
                posted.add(handle)
        return True

    deadline = time.monotonic() + 14
    while targets and time.monotonic() < deadline:
        user.EnumWindows(request_close, 0)
        _, targets = psutil.wait_procs(targets, timeout=0.25)
    return not targets


def purge_profile():
    root = profile_root()
    known_files = {
        "config": ("settings.json", "overlay.json", "games.json", "game-artwork.json"),
        "logs": ("MoonSlide.log", "gaming-fps.log", "gaming-fps.log.1", "gaming-fps.log.2", "install-components.log"),
    }
    for folder, files in known_files.items():
        directory = root / folder
        try:
            checked_directory(directory)
        except OSError:
            continue
        for name in files:
            path = directory / name
            try:
                if not is_link(path.lstat()) and path.is_file():
                    path.unlink()
            except OSError:
                continue
        try:
            directory.rmdir()
        except OSError:
            pass
    directory = cover_cache()
    try:
        checked_directory(directory)
        covers = tuple(directory.iterdir())
    except OSError:
        covers = ()
    for path in covers:
        if re.fullmatch(r"(?:[0-9]{1,10}\.(?:jpg|png)|tmp[a-z0-9_]{8}\.download)", path.name):
            try:
                if not is_link(path.lstat()) and path.is_file():
                    path.unlink()
            except OSError:
                continue
    for folder in (directory, directory.parent):
        try:
            checked_directory(folder)
            folder.rmdir()
        except OSError:
            pass
    try:
        root.rmdir()
    except OSError:
        pass
