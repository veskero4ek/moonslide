import os
import sys
import time
import math
import json
import psutil
import atexit
import platform
import threading
import subprocess
import tempfile
import ctypes

from pathlib import Path
from collections import deque
from core.sensors import HardwareSensors

HISTORY_LIMIT = 300


def get_cpu_name():
    if os.name == "nt":
        try:
            import winreg

            path = (
                r"HARDWARE\DESCRIPTION\System"
                r"\CentralProcessor\0"
            )

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, path
            ) as key:
                return winreg.QueryValueEx(
                    key, "ProcessorNameString"
                )[0].strip()

        except OSError:
            pass

    return platform.processor() or "Unknown CPU"


def cpu_topology():
    physical = psutil.cpu_count(logical=False)
    if os.name == "nt":
        query = ctypes.windll.kernel32.GetActiveProcessorCount
        query.argtypes = [ctypes.c_ushort]
        query.restype = ctypes.c_uint
        logical = query(0xFFFF) or psutil.cpu_count(logical=True)
    else:
        logical = psutil.cpu_count(logical=True)
    return physical, logical


# Проверяем корректность показаний
def valid(value, minimum=0, maximum=math.inf):
    return (
        value is not None
        and math.isfinite(value)
        and minimum <= value <= maximum
    )


# Поиск нужного датчика
def find_sensor(
    device, sensor_type, names,
    minimum=0, maximum=math.inf
):
    for name in names:
        for sensor in device["sensors"]:
            if (
                sensor["type"] == sensor_type
                and sensor["name"].casefold() == name.casefold()
                and valid(
                    sensor["value"], minimum, maximum
                )
            ):
                return sensor["value"]

    return None


# Видеопамять в МиБ
def memory_value(device, names, minimum=0):
    for name in names:
        for sensor in device["sensors"]:
            if sensor["name"].casefold() != name.casefold():
                continue

            value = sensor["value"]

            if not valid(value, minimum):
                continue

            if sensor["type"] == "SmallData":
                return value

            if sensor["type"] == "Data":
                return value * 1024

    return None


# Обработка датчиков процессора
def read_cpu(device):

    temperature = find_sensor(
        device,
        "Temperature",
        [
            "Core (Tdie)",
            "Core (Tctl/Tdie)",
            "CPU (Tctl/Tdie)",
            "CPU Tctl/Tdie",
            "CPU Package",
            "Core (Tctl)",
            "Core Max",
            "Core Average",
            "CPU Core"
        ],
        1, 150
    )

    power = find_sensor(
        device,
        "Power",
        ["CPU Package", "Package", "CPU Total", "Package Power", "CPU Package Power"],
        0.01
    )

    clock = find_sensor(
        device,
        "Clock",
        ["Cores (Average)", "Core Average"],
        1
    )

    return {
        "temperature": temperature,
        "power": power,
        "frequency": (
            clock / 1000
            if clock is not None else None
        )
    }


# Пустая карточка видеокарты
def empty_gpu(name="Detecting GPU..."):
    return {
        "name": name,
        "usage": None,
        "temperature": None,
        "hotspot": None,
        "memory_temperature": None,
        "used": None,
        "total": None,
        "power": None,
        "clock": None,
        "fan": None
    }


# Универсальная обработка GPU
def read_gpu(device):
    gpu = empty_gpu(device["name"])

    gpu["usage"] = find_sensor(
        device, "Load",
        ["GPU Core", "GPU Total", "GPU Load"],
        0, 100
    )

    # Запасной вариант для встроенной графики:
    # нагрузка самого занятого графического движка
    if gpu["usage"] is None:
        engines = [
            s["value"]
            for s in device["sensors"]
            if s["type"] == "Load"
            and s["name"].startswith("D3D ")
            and valid(s["value"], 0, 100)
        ]

        if engines:
            gpu["usage"] = max(engines)

    gpu["temperature"] = find_sensor(
        device, "Temperature",
        ["GPU Core", "GPU Temperature", "GPU"],
        1, 150
    )

    gpu["hotspot"] = find_sensor(
        device, "Temperature",
        ["GPU Hot Spot", "GPU Hotspot"],
        1, 150
    )

    gpu["memory_temperature"] = find_sensor(
        device, "Temperature",
        ["GPU Memory Junction", "GPU Memory"],
        1, 150
    )

    gpu["power"] = find_sensor(
        device, "Power",
        ["GPU Total", "GPU Package", "GPU Power"]
    )

    gpu["clock"] = find_sensor(
        device, "Clock", ["GPU Core"]
    )

    gpu["fan"] = find_sensor(
        device, "Fan",
        ["GPU Fan", "GPU Fan 1", "GPU"]
    )

    # Сначала пробуем собственную память GPU
    # Затем выделенную память Windows
    gpu["used"] = memory_value(
        device,
        ["GPU Memory Used"]
    )

    gpu["total"] = memory_value(
        device,
        ["GPU Memory Total"],
        minimum=0.01
    )

    if gpu["used"] is None or gpu["total"] is None:
        gpu["used"] = memory_value(
            device,
            ["D3D Dedicated Memory Used"]
        )

        gpu["total"] = memory_value(
            device,
            ["D3D Dedicated Memory Total"],
            minimum=0.01
        )

    return gpu


# Старый мониторинг GPU как резервный вариант
def fallback_gpu():
    try:
        with tempfile.TemporaryDirectory(prefix="moonslide-gpu-") as directory:
            report = Path(directory) / "gpu.json"
            command = (
                [sys.executable, "--gpu-probe", str(report)] if getattr(sys, "frozen", False)
                else [sys.executable, "-m", "core.gpu", str(report)]
            )
            result = subprocess.run(
                command,
                cwd=Path(__file__).resolve().parent.parent,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            if result.returncode == 0:
                gpu = empty_gpu()
                gpu.update(json.loads(report.read_text(encoding="utf-8")))
                return gpu

    except Exception as error:
        print("GPU fallback:", error)

    return empty_gpu("GPU sensors unavailable")


class SystemMonitor:

    def __init__(self):
        self.cpu_name = get_cpu_name()

        self.cores, self.threads = cpu_topology()

        self.drive = (
            os.environ.get("SystemDrive", "C:") + "\\"
            if os.name == "nt" else "/"
        )

        self.history = {
            "cpu": deque(maxlen=HISTORY_LIMIT),
            "gpu": deque(maxlen=HISTORY_LIMIT),
            "ram": deque(maxlen=HISTORY_LIMIT),
            "disk": deque(maxlen=60)
        }

        self.gpu_histories = {}

        self.last_network = psutil.net_io_counters()
        self.last_time = time.monotonic()

        # Последние данные аппаратных датчиков
        self.hardware = {
            "cpu": {},
            "gpus": [],
            "source": "Initializing sensors..."
        }

        self.request = threading.Event()
        self.stop_event = threading.Event()

        self.worker = threading.Thread(
            target=self.sensor_worker,
            daemon=True
        )

        self.worker.start()

        atexit.register(self.close)

        psutil.cpu_percent()

    # Отдельный поток чтения датчиков
    def sensor_worker(self):

        sensors = None
        fallback = None
        last_fallback = float("-inf")

        try:
            try:
                sensors = HardwareSensors()

            except Exception as error:
                print("Hardware sensors:", error)

            while not self.stop_event.is_set():

                if not self.request.wait(timeout=0.5):
                    continue

                self.request.clear()

                if self.stop_event.is_set():
                    break

                cpu_data = {}
                gpus = []

                source = "Basic monitoring"

                if sensors is not None:
                    try:
                        devices = sensors.read_all()

                        for device in devices:

                            if device["type"] == "Cpu":
                                if not cpu_data:
                                    cpu_data = read_cpu(device)

                            elif device["type"].startswith("Gpu"):
                                gpus.append(read_gpu(device))

                        source = "LibreHardwareMonitor"

                    except Exception as error:
                        print("Sensor update:", error)

                # Если библиотека не обнаружила GPU,
                # используем старый модуль.
                if not gpus:
                    now = time.monotonic()

                    if now - last_fallback >= 15:
                        fallback = fallback_gpu()
                        last_fallback = now

                    if fallback:
                        gpus = [fallback]

                # Основная GPU — с наибольшей VRAM
                gpus.sort(
                    key=lambda gpu: gpu["total"] or 0,
                    reverse=True
                )

                self.hardware = {
                    "cpu": cpu_data,
                    "gpus": gpus,
                    "source": source
                }

        finally:
            if sensors is not None:
                try:
                    sensors.close()
                except Exception:
                    pass

    def close(self):
        self.stop_event.set()
        self.request.set()

        if self.worker.is_alive():
            self.worker.join(timeout=2)

    # Сетевые показатели
    def get_network(self):
        current = psutil.net_io_counters()
        now = time.monotonic()

        elapsed = max(
            now - self.last_time, 0.001
        )

        download = 0
        upload = 0

        if current and self.last_network:
            download = max(
                0,
                current.bytes_recv
                - self.last_network.bytes_recv
            ) / elapsed

            upload = max(
                0,
                current.bytes_sent
                - self.last_network.bytes_sent
            ) / elapsed

        self.last_network = current
        self.last_time = now

        return {
            "download": download,
            "upload": upload
        }

    def reset_network(self):
        self.last_network = psutil.net_io_counters()
        self.last_time = time.monotonic()
        psutil.cpu_percent()

    # Получение всех системных данных
    def sample(self):

        self.request.set()

        hardware = self.hardware

        cpu_data = hardware["cpu"]
        gpus = hardware["gpus"]

        cpu = psutil.cpu_percent()
        ram = psutil.virtual_memory()

        ghz = cpu_data.get("frequency")

        if ghz is None:
            try:
                frequency = psutil.cpu_freq()

                if frequency:
                    ghz = frequency.current / 1000

            except (OSError, NotImplementedError):
                pass

        try:
            disk = psutil.disk_usage(self.drive)

        except OSError:
            disk = None

        gpu = gpus[0] if gpus else empty_gpu()

        self.history["cpu"].append(cpu)
        self.history["ram"].append(ram.percent)
        self.history["gpu"].append(gpu["usage"])

        self.history["disk"].append(
            disk.percent if disk else None
        )

        # Отдельная история каждой видеокарты
        for index, card in enumerate(gpus):

            key = f'{index}: {card["name"]}'

            if key not in self.gpu_histories:
                self.gpu_histories[key] = deque(maxlen=HISTORY_LIMIT)

            self.gpu_histories[key].append(card["usage"])

        uptime = max(
            0, int(time.time() - psutil.boot_time())
        )

        return {
            "cpu": cpu,
            "cpu_name": self.cpu_name,
            "cpu_frequency": ghz,
            "cpu_temperature": cpu_data.get("temperature"),
            "cpu_power": cpu_data.get("power"),
            "cores": self.cores,
            "threads": self.threads,
            "gpu": gpu,
            "gpus": gpus,
            "gpu_histories": self.gpu_histories,
            "ram": ram,
            "disk": disk,
            "drive": self.drive,
            "network": self.get_network(),
            "uptime": uptime,
            "source": hardware["source"],
            "system": (
                f"{platform.system()} {platform.release()}"
            )
        }
