
import os
import ctypes as c
import subprocess
import shutil
import csv

from pathlib import Path
from core.windows_process import capture_external


# Структура информации о видеокарте AMD
class AdapterInfo(c.Structure):
    _fields_ = [
        ("size", c.c_int),
        ("index", c.c_int),
        ("udid", c.c_char * 256),
        ("bus", c.c_int),
        ("device", c.c_int),
        ("function", c.c_int),
        ("vendor", c.c_int),
        ("name", c.c_char * 256),
        ("display", c.c_char * 256),
        ("present", c.c_int),
        ("exists", c.c_int),
        ("driver_path", c.c_char * 256),
        ("driver_path_ext", c.c_char * 256),
        ("pnp", c.c_char * 256),
        ("os_display", c.c_int)
    ]


# Структура видеопамяти
class MemoryInfo(c.Structure):
    _fields_ = [
        ("size", c.c_longlong),
        ("memory_type", c.c_char * 256),
        ("bandwidth", c.c_longlong),
        ("hyper_memory", c.c_longlong),
        ("invisible_memory", c.c_longlong),
        ("visible_memory", c.c_longlong)
    ]


# Отдельный аппаратный датчик
class Sensor(c.Structure):
    _fields_ = [
        ("supported", c.c_int),
        ("value", c.c_int)
    ]


# Все аппаратные датчики AMD
class SensorData(c.Structure):
    _fields_ = [
        ("size", c.c_int),
        ("sensors", Sensor * 256)
    ]


class Temperature(c.Structure):
    _fields_ = [
        ("size", c.c_int),
        ("value", c.c_int)
    ]


def empty_gpu(name="GPU unavailable"):
    return {
        "name": name,
        "usage": None,
        "temperature": None,
        "used": None,
        "total": None
    }


# Чтение данных AMD
def read_amd():

    if os.name != "nt":
        return None

    # Библиотека установлена вместе с драйвером AMD
    dll_path = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32"
        / "atiadlxx.dll"
    )

    dll = c.CDLL(str(dll_path))

    context = c.c_void_p()

    # Выделение памяти для AMD API
    runtime = c.CDLL("msvcrt.dll")

    runtime.malloc.argtypes = [c.c_size_t]
    runtime.malloc.restype = c.c_void_p

    callback_type = c.WINFUNCTYPE(
        c.c_void_p, c.c_int
    )

    @callback_type
    def allocate(size):
        if size <= 0:
            return None

        return runtime.malloc(size)

    # Подключение функций драйвера
    def api(name, arguments):
        function = getattr(dll, name, None)

        if function is not None:
            function.argtypes = arguments
            function.restype = c.c_int

        return function

    create = api(
        "ADL2_Main_Control_Create",
        [
            callback_type,
            c.c_int,
            c.POINTER(c.c_void_p)
        ]
    )

    destroy = api(
        "ADL2_Main_Control_Destroy",
        [c.c_void_p]
    )

    if create is None or destroy is None:
        return None

    if create(allocate, 1, c.byref(context)) != 0:
        return None

    try:
        # Определяем количество адаптеров
        get_count = api(
            "ADL2_Adapter_NumberOfAdapters_Get",
            [c.c_void_p, c.POINTER(c.c_int)]
        )

        get_adapters = api(
            "ADL2_Adapter_AdapterInfo_Get",
            [
                c.c_void_p,
                c.POINTER(AdapterInfo),
                c.c_int
            ]
        )

        if get_count is None or get_adapters is None:
            return None

        count = c.c_int()

        if get_count(context, c.byref(count)) != 0:
            return None

        if not 0 < count.value <= 256:
            return None

        adapters = (AdapterInfo * count.value)()

        for adapter in adapters:
            adapter.size = c.sizeof(AdapterInfo)

        result = get_adapters(
            context,
            adapters,
            c.sizeof(adapters)
        )

        if result != 0:
            return None

        # Функции мониторинга
        get_memory = api(
            "ADL2_Adapter_MemoryInfo2_Get",
            [
                c.c_void_p,
                c.c_int,
                c.POINTER(MemoryInfo)
            ]
        )

        get_vram = api(
            "ADL2_Adapter_DedicatedVRAMUsage_Get",
            [
                c.c_void_p,
                c.c_int,
                c.POINTER(c.c_int)
            ]
        )

        get_sensors = api(
            "ADL2_New_QueryPMLogData_Get",
            [
                c.c_void_p,
                c.c_int,
                c.POINTER(SensorData)
            ]
        )

        get_temperature = api(
            "ADL2_Overdrive5_Temperature_Get",
            [
                c.c_void_p,
                c.c_int,
                c.c_int,
                c.POINTER(Temperature)
            ]
        )

        cards = []
        seen = set()

        for adapter in adapters:

            name = adapter.name.decode(
                "utf-8", errors="replace"
            ).strip()

            if not name or not adapter.exists:
                continue

            if (
                adapter.vendor not in (1002, 0x1002)
                and "radeon" not in name.lower()
                and "amd" not in name.lower()
            ):
                continue

            key = (
                adapter.bus,
                adapter.device,
                adapter.function
            )

            if key in seen:
                continue

            seen.add(key)

            index = adapter.index
            gpu = empty_gpu(name)

            # Общий объём видеопамяти
            if get_memory is not None:

                memory = MemoryInfo()

                if get_memory(
                    context,
                    index,
                    c.byref(memory)
                ) == 0:

                    if memory.size > 0:
                        gpu["total"] = (
                            memory.size / 1024**2
                        )

            # Использование видеопамяти
            if get_vram is not None:

                used = c.c_int()

                if get_vram(
                    context,
                    index,
                    c.byref(used)
                ) == 0:

                    if used.value >= 0:
                        gpu["used"] = float(used.value)

            # Аппаратные датчики
            if get_sensors is not None:

                data = SensorData()
                data.size = c.sizeof(SensorData)

                if get_sensors(
                    context,
                    index,
                    c.byref(data)
                ) == 0:

                    # 19 — загрузка графического ядра
                    usage = data.sensors[19]

                    if (
                        usage.supported
                        and 0 <= usage.value <= 100
                    ):
                        gpu["usage"] = float(usage.value)

                    # 8 — температура GPU Edge
                    temperature = data.sensors[8]

                    if (
                        temperature.supported
                        and -20 <= temperature.value <= 150
                    ):
                        gpu["temperature"] = float(
                            temperature.value
                        )

            # Запасной способ получения температуры
            if (
                gpu["temperature"] is None
                and get_temperature is not None
            ):
                temperature = Temperature()
                temperature.size = c.sizeof(Temperature)

                if get_temperature(
                    context,
                    index,
                    0,
                    c.byref(temperature)
                ) == 0:

                    value = temperature.value / 1000

                    if -20 <= value <= 150:
                        gpu["temperature"] = value

            cards.append(gpu)

        if not cards:
            return None

        # Выбираем карту с наибольшим объёмом VRAM
        # Это помогает отличить дискретную GPU от встроенной
        return max(
            cards,
            key=lambda gpu: gpu["total"] or 0
        )

    finally:
        destroy(context)


# Поддержка NVIDIA
def read_nvidia():

    executable = shutil.which("nvidia-smi")

    if not executable:
        return None

    flags = (
        subprocess.CREATE_NO_WINDOW
        if os.name == "nt" else 0
    )

    result = capture_external(
        [
            executable,
            "--query-gpu=name,utilization.gpu,"
            "temperature.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits"
        ],
        text=True,
        timeout=4,
        creationflags=flags,
        errors="replace"
    )

    if result.returncode != 0:
        return None

    rows = list(csv.reader(result.stdout.splitlines()))

    if not rows or len(rows[0]) < 5:
        return None

    values = [value.strip() for value in rows[0]]

    def number(value):
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    return {
        "name": values[0],
        "usage": number(values[1]),
        "temperature": number(values[2]),
        "used": number(values[3]),
        "total": number(values[4])
    }


# Определение названия через Windows
def read_windows_name():

    if os.name != "nt":
        return "Unknown GPU"

    result = capture_external(
        [
            str(Path(os.environ.get("SystemRoot", r"C:\Windows"))
                / "System32/WindowsPowerShell/v1.0/powershell.exe"),
            "-NoProfile",
            "-Command",
            "(Get-CimInstance Win32_VideoController).Name"
        ],
        text=True,
        timeout=5,
        creationflags=subprocess.CREATE_NO_WINDOW,
        errors="replace"
    )

    return (
        " / ".join(result.stdout.strip().splitlines())
        or "Unknown GPU"
    )


# Универсальная функция получения данных
def read_gpu():

    for reader in (read_amd, read_nvidia):

        try:
            data = reader()

            if data is not None:
                return data

        except Exception as error:
            print(f"{reader.__name__}: {error}")

    try:
        return empty_gpu(read_windows_name())

    except Exception as error:
        print(f"GPU detection: {error}")

        return empty_gpu()


# Отдельная проверка модуля
def write_probe(path):
    import json

    with open(path, "x", encoding="utf-8") as output:
        json.dump(read_gpu(), output, ensure_ascii=False)


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) == 2:
        write_probe(sys.argv[1])
    else:
        print(json.dumps(read_gpu(), indent=4, ensure_ascii=False))
