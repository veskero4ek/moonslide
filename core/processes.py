
import os
import time
import psutil
import threading


class ProcessMonitor:

    def __init__(self):
        self.previous = {}
        self.snapshot = (0, [])
        self.busy = False
        self.cpu_count = psutil.cpu_count() or 1

    # Запуск сканирования в отдельном потоке
    def request(self):
        if self.busy:
            return

        self.busy = True

        threading.Thread(
            target=self.scan,
            daemon=True
        ).start()

    # Получение списка процессов
    def scan(self):
        try:
            rows = []
            current = {}

            if hasattr(psutil.process_iter, "cache_clear"):
                psutil.process_iter.cache_clear()

            for process in psutil.process_iter([
                "pid",
                "name",
                "cpu_times",
                "memory_info",
                "create_time"
            ]):

                try:
                    info = process.info

                    pid = info["pid"]
                    created = info["create_time"]
                    name = info["name"] or "Unknown"

                    key = (pid, created)
                    now = time.monotonic()

                    cpu = None
                    times = info["cpu_times"]

                    if times is not None and created is not None:
                        total = times.user + times.system

                        current[key] = (now, total)

                        if key in self.previous:
                            old_time, old_total = self.previous[key]
                            elapsed = now - old_time

                            if elapsed > 0:
                                cpu = (
                                    (total - old_total)
                                    / elapsed
                                    / self.cpu_count
                                    * 100
                                )

                                cpu = max(0, min(100, cpu))

                    memory = info["memory_info"]

                    ram = (
                        memory.rss / 1024**2
                        if memory is not None else None
                    )

                    rows.append({
                        "pid": pid,
                        "name": name,
                        "cpu": cpu,
                        "ram": ram,
                        "created": created
                    })

                except (
                    psutil.NoSuchProcess,
                    psutil.AccessDenied,
                    psutil.ZombieProcess
                ):
                    continue

            self.previous = current

            version = self.snapshot[0] + 1
            self.snapshot = (version, rows)

        except Exception as error:
            print("Process monitor:", error)

        finally:
            self.busy = False

    # Завершение выбранного процесса
    def terminate(self, row):
        pid = row["pid"]

        protected = {
            "system",
            "system idle process",
            "registry",
            "csrss.exe",
            "wininit.exe",
            "winlogon.exe",
            "lsass.exe",
            "services.exe",
            "smss.exe",
            "svchost.exe"
        }

        if pid in (0, 4, os.getpid()):
            raise PermissionError(
                "This process is protected."
            )

        if row["name"].lower() in protected:
            raise PermissionError(
                "Critical system process."
            )

        if row["created"] is None:
            raise PermissionError(
                "Cannot verify process identity."
            )

        process = psutil.Process(pid)

        # Проверяем, что PID не был занят другим процессом
        if process.create_time() != row["created"]:
            raise RuntimeError(
                "Process has already changed."
            )

        if process.name().lower() in protected:
            raise PermissionError(
                "Critical system process."
            )

        process.terminate()
