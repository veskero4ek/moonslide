
import os
import math
import time
import psutil
import threading

from collections import deque
from core.i18n import quantity, tr
from core.sensors import get_storage_snapshot


# Форматирование размера файлов
def format_size(value, per_second=False):

    if value is None:
        return tr("N/A")

    value = float(value)

    for unit in (
        "B", "KiB", "MiB", "GiB", "TiB"
    ):

        if value < 1024 or unit == "TiB":
            return quantity(value, f" {unit}/s" if per_second else f" {unit}")

        value /= 1024


def format_speed(value):

    if value is None:
        return "N/A"

    return format_size(value, per_second=True)


# Поиск аппаратного датчика
def find_sensor(
    device, types, names,
    minimum=0, maximum=math.inf
):

    for name in names:

        for sensor in device["sensors"]:

            value = sensor["value"]

            if (
                sensor["type"] in types
                and sensor["name"].casefold()
                == name.casefold()
                and math.isfinite(value)
                and minimum <= value <= maximum
            ):
                return value

    return None


class StorageMonitor:

    def __init__(self):

        self.busy = False

        self.last_io = None
        self.last_time = None
        self.last_volume_check = float("-inf")

        self.volumes = []

        self.read_history = deque(maxlen=60)
        self.write_history = deque(maxlen=60)

        self.snapshot = {
            "version": 0,
            "volumes": [],
            "physical": [],
            "total": 0,
            "free": 0,
            "read": None,
            "write": None,
            "read_history": [],
            "write_history": [],
            "error": None
        }

    # Запрашиваем новые данные
    def request(self):

        if self.busy:
            return

        self.busy = True

        threading.Thread(
            target=self.scan,
            daemon=True
        ).start()

    # Получение логических разделов
    def get_volumes(self):

        volumes = []
        seen = set()

        for partition in psutil.disk_partitions(
            all=False
        ):

            path = partition.mountpoint

            key = os.path.normcase(
                os.path.normpath(path)
            )

            if key in seen:
                continue

            options = partition.opts.lower().split(",")

            if (
                "cdrom" in options
                or "remote" in options
                or not partition.fstype
            ):
                continue

            try:
                usage = psutil.disk_usage(path)

                if usage.total <= 0:
                    continue

                volumes.append({
                    "name": partition.device or path,
                    "path": path,
                    "filesystem": partition.fstype,
                    "total": usage.total,
                    "used": usage.used,
                    "free": usage.free,
                    "percent": usage.percent
                })

                seen.add(key)

            except OSError:
                continue

        return sorted(
            volumes,
            key=lambda item: item["name"].casefold()
        )

    # Датчики физических накопителей
    def get_physical(self):

        updated, devices = get_storage_snapshot()

        # Не используем слишком старые показания
        if time.monotonic() - updated > 15:
            return []

        drives = []

        for device in devices:

            temperature = find_sensor(
                device,
                ("Temperature",),
                [
                    "Temperature",
                    "Composite Temperature",
                    "Drive Temperature",
                    "Temperature Sensor 1"
                ],
                1, 150
            )

            life = find_sensor(
                device,
                ("Level",),
                [
                    "Remaining Life",
                    "Remaining Life Percentage"
                ],
                0, 100
            )

            # Некоторые NVMe сообщают процент износа
            if life is None:

                wear = find_sensor(
                    device,
                    ("Level",),
                    ["Percentage Used"],
                    0
                )

                if wear is not None:
                    life = max(0, 100 - wear)

            drives.append({
                "id": device["id"],
                "name": device["name"],
                "temperature": temperature,
                "life": life
            })

        return drives

    # Общая скорость чтения и записи
    def get_activity(self):

        try:
            current = psutil.disk_io_counters()

        except (OSError, RuntimeError):
            current = None

        now = time.monotonic()

        read = None
        write = None

        if (
            current is not None
            and self.last_io is not None
            and self.last_time is not None
        ):

            elapsed = now - self.last_time

            if 0 < elapsed <= 5:

                read = max(
                    0,
                    current.read_bytes
                    - self.last_io.read_bytes
                ) / elapsed

                write = max(
                    0,
                    current.write_bytes
                    - self.last_io.write_bytes
                ) / elapsed

            elif elapsed > 5:

                self.read_history.clear()
                self.write_history.clear()

        self.last_io = current
        self.last_time = now

        return read, write

    # Основной сбор данных
    def scan(self):

        try:

            now = time.monotonic()

            # Объём дисков обновляем раз в 4 секунды
            if now - self.last_volume_check >= 4:

                self.volumes = self.get_volumes()
                self.last_volume_check = now

            physical = self.get_physical()

            read, write = self.get_activity()

            self.read_history.append(read)
            self.write_history.append(write)

            self.snapshot = {
                "version": (
                    self.snapshot["version"] + 1
                ),

                "volumes": self.volumes,

                "physical": physical,

                "total": sum(
                    drive["total"]
                    for drive in self.volumes
                ),

                "free": sum(
                    drive["free"]
                    for drive in self.volumes
                ),

                "read": read,
                "write": write,

                "read_history": list(
                    self.read_history
                ),

                "write_history": list(
                    self.write_history
                ),

                "error": None
            }

        except Exception as error:

            print("Storage monitor:", error)

            self.snapshot = {
                **self.snapshot,
                "version": (
                    self.snapshot["version"] + 1
                ),
                "error": str(error)
            }

        finally:
            self.busy = False
