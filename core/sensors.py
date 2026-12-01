import sys
import time

from core.paths import BUNDLE_ROOT


LIBRARY = BUNDLE_ROOT / "libs" / "hardware"

DLL = LIBRARY / "LibreHardwareMonitorLib.dll"


# Последние полученные данные накопителей
_storage_snapshot = (0, [])


def get_storage_snapshot():
    return _storage_snapshot


class HardwareSensors:

    def __init__(self):

        if not DLL.is_file():
            raise FileNotFoundError(
                f"Library not found: {DLL}"
            )

        sys.path.insert(0, str(LIBRARY))

        from pythonnet import load

        load("netfx")

        import clr

        clr.AddReference(str(DLL))

        from LibreHardwareMonitor.Hardware import Computer

        self.computer = Computer()

        self.computer.IsCpuEnabled = True
        self.computer.IsGpuEnabled = True

        # Включаем датчики накопителей
        self.computer.IsStorageEnabled = True

        self.computer.Open()

    # Чтение отдельного устройства
    def read_hardware(self, hardware):

        hardware.Update()

        result = {
            "name": str(hardware.Name),
            "type": str(hardware.HardwareType),
            "id": str(hardware.Identifier),
            "sensors": []
        }

        for sensor in hardware.Sensors:

            if sensor.Value is not None:

                result["sensors"].append({
                    "name": str(sensor.Name),
                    "type": str(sensor.SensorType),
                    "value": float(sensor.Value)
                })

        return result

    # Чтение всех устройств
    def read_all(self):

        global _storage_snapshot

        devices = []

        def visit(hardware):

            try:
                devices.append(
                    self.read_hardware(hardware)
                )

            except Exception as error:
                print("Hardware sensor:", error)

            for subhardware in hardware.SubHardware:
                visit(subhardware)

        for hardware in self.computer.Hardware:
            visit(hardware)

        # Отдельно сохраняем датчики накопителей
        storage = [
            device for device in devices
            if device["type"] == "Storage"
        ]

        _storage_snapshot = (
            time.monotonic(),
            storage
        )

        return devices

    def close(self):
        self.computer.Close()


# Проверка датчиков через терминал
if __name__ == "__main__":

    monitor = HardwareSensors()

    try:

        monitor.read_all()
        time.sleep(2)

        for device in monitor.read_all():

            print("\n" + "=" * 50)
            print("Device:", device["name"])
            print("Type:", device["type"])
            print("=" * 50)

            for sensor in device["sensors"]:

                print(
                    f'{sensor["type"]:15} '
                    f'{sensor["name"]:30} '
                    f'{sensor["value"]:.2f}'
                )

    finally:
        monitor.close()
