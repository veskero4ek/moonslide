from core.i18n import Formatted, quantity, resolve, tr
from ui.localized import tk
import os
import json
import math
import ctypes

from ctypes import wintypes
from core.paths import settings_path


CONFIG = settings_path("overlay.json")

TRANSPARENT_COLOR = "#010203"


# Smart Colors
WHITE = "#FFFFFF"
GREEN = "#58D6A0"
YELLOW = "#FBBF24"
RED = "#FF626E"
GRAY = "#98A3B9"


# Пороговые значения
THRESHOLDS = {
    "cpu_temp": (75, 90),
    "gpu_temp": (75, 85),
    "ram": (75, 90),
    "vram": (80, 95)
}


DEFAULTS = {
    "title": False,
    "fps": True,
    "frametime": True,
    "gpu_load": True,
    "gpu_temp": True,
    "cpu_load": True,
    "cpu_temp": True,
    "ram": True,
    "vram": True,
    "transparent": True,
    "topmost": True,
    "locked": False,
    "clickthrough": False,
    "opacity": 100,
    "font_size": 14,
    "layout": "Vertical",
    "x": 30,
    "y": 70
}


# Загрузка настроек
def load_options():
    options = DEFAULTS.copy()

    try:
        data = json.loads(
            CONFIG.read_text(encoding="utf-8")
        )

        for key, default in DEFAULTS.items():
            value = data.get(key)

            if type(value) is type(default):
                options[key] = value

    except (OSError, ValueError, AttributeError):
        pass

    options["opacity"] = max(
        20, min(100, options["opacity"])
    )

    options["font_size"] = max(
        10, min(28, options["font_size"])
    )

    if options["layout"] not in (
        "Vertical", "Compact"
    ):
        options["layout"] = "Vertical"

    return options


# Сохранение настроек
def save_options(options):
    try:
        CONFIG.parent.mkdir(
            parents=True, exist_ok=True
        )

        CONFIG.write_text(
            json.dumps(options, indent=4),
            encoding="utf-8"
        )

        return True

    except OSError as error:
        print("Overlay settings:", error)
        return False


# Проверка значения
def is_valid(value):
    return (
        isinstance(value, (int, float))
        and math.isfinite(value)
        and value >= 0
    )


def format_value(value, unit="", digits=0):

    if not is_valid(value):
        return tr("N/A")

    return quantity(value, unit, digits)


# ==========================================
# SMART COLORS — автоматическая оценка
# ==========================================

def metric_color(key, value):

    if not is_valid(value):
        return GRAY

    # FPS
    if key == "fps":

        if value < 40:
            return RED

        if value < 60:
            return YELLOW

        if value >= 120:
            return GREEN

        return WHITE

    # Время кадра
    if key == "frametime":

        if value > 25:
            return RED

        if value > 1000 / 60:
            return YELLOW

        return WHITE

    # Температуры и заполнение памяти
    if key in THRESHOLDS:

        warning, critical = THRESHOLDS[key]

        if value >= critical:
            return RED

        if value >= warning:
            return YELLOW

        return WHITE

    # Загрузка CPU и GPU
    # Высокая нагрузка не всегда проблема
    return WHITE


# Управление пропуском кликов Windows
def set_clickthrough(window, options):

    if os.name != "nt":
        return

    user32 = ctypes.WinDLL(
        "user32", use_last_error=True
    )

    user32.GetAncestor.argtypes = [
        wintypes.HWND,
        wintypes.UINT
    ]

    user32.GetAncestor.restype = wintypes.HWND

    hwnd = user32.GetAncestor(
        window.winfo_id(), 2
    )

    if not hwnd:
        raise OSError("Overlay window not found")

    get_style = user32.GetWindowLongW

    get_style.argtypes = [
        wintypes.HWND,
        ctypes.c_int
    ]

    get_style.restype = wintypes.LONG

    set_style = user32.SetWindowLongW

    set_style.argtypes = [
        wintypes.HWND,
        ctypes.c_int,
        wintypes.LONG
    ]

    set_style.restype = wintypes.LONG

    GWL_EXSTYLE = -20

    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020

    ctypes.set_last_error(0)

    style = get_style(hwnd, GWL_EXSTYLE)

    if style == 0 and ctypes.get_last_error():
        raise ctypes.WinError(
            ctypes.get_last_error()
        )

    enabled = (
        options["locked"]
        and options["clickthrough"]
    )

    if enabled:

        new_style = (
            style
            | WS_EX_LAYERED
            | WS_EX_TRANSPARENT
        )

    else:
        new_style = style & ~WS_EX_TRANSPARENT

    ctypes.set_last_error(0)

    result = set_style(
        hwnd,
        GWL_EXSTYLE,
        new_style
    )

    if result == 0 and ctypes.get_last_error():
        raise ctypes.WinError(
            ctypes.get_last_error()
        )

    if enabled:

        function = user32.SetLayeredWindowAttributes

        function.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            wintypes.BYTE,
            wintypes.DWORD
        ]

        function.restype = wintypes.BOOL

        alpha = round(
            options["opacity"] / 100 * 255
        )

        flags = 0x02

        if options["transparent"]:
            flags |= 0x01

        if not function(
            hwnd, 0x030201, alpha, flags
        ):
            raise ctypes.WinError(
                ctypes.get_last_error()
            )


# ==========================================
# ГЛАВНОЕ ОКНО ОВЕРЛЕЯ
# ==========================================

class PerformanceOverlay(tk.Toplevel):

    def __init__(
        self, parent, palette, options, on_close
    ):

        super().__init__(parent)

        self.withdraw()

        self.p = palette
        self.options = options
        self.on_close = on_close

        self.labels = {}
        self.signature = None

        self.drag_x = None
        self.drag_y = None

        self.overrideredirect(True)

        self.bind(
            "<Escape>",
            lambda event: self.on_close()
        )

        self.bind(
            "<Button-1>", self.start_drag
        )

        self.bind(
            "<B1-Motion>", self.drag
        )

        self.bind(
            "<ButtonRelease-1>", self.finish_drag
        )

        self.apply_settings()

        self.deiconify()
        self.update_idletasks()

        self.apply_settings()

    # Прозрачность после закрепления
    def is_transparent(self):

        return (
            os.name == "nt"
            and self.options["transparent"]
            and self.options["locked"]
        )

    # Создание содержимого
    def build_content(self):

        for widget in self.winfo_children():
            widget.destroy()

        self.labels.clear()

        p = self.p
        options = self.options

        unlocked = not options["locked"]

        bg = (
            TRANSPARENT_COLOR
            if self.is_transparent()
            else p["CARD"]
        )

        cursor = "fleur" if unlocked else "arrow"

        self.configure(
            bg=bg,
            cursor=cursor
        )

        body = tk.Frame(
            self,
            bg=bg,
            padx=10,
            pady=6,
            cursor=cursor,
            highlightthickness=1 if unlocked else 0,
            highlightbackground=p["PURPLE"]
        )

        body.pack(
            fill="both",
            expand=True
        )

        # Панель перемещения
        if unlocked:

            tk.Label(
                body,
                text="::  DRAG TO MOVE  ::",
                bg=p["SIDEBAR"],
                fg=p["PURPLE"],
                font=("Segoe UI", 9, "bold"),
                cursor="fleur",
                pady=5
            ).pack(
                fill="x",
                pady=(0, 7)
            )

        # Название MoonSlide
        if options["title"]:

            tk.Label(
                body,
                text="MOONSLIDE",
                bg=bg,
                fg=p["PURPLE"],
                cursor=cursor,
                font=(
                    "Segoe UI",
                    options["font_size"],
                    "bold"
                )
            ).pack(
                anchor="w",
                pady=(0, 7)
            )

        # Доступные показатели
        fields = [
            ("fps", "FPS", p["GREEN"]),
            ("frametime", "TIME", p["PURPLE"]),
            ("gpu_load", "GPU", p["GREEN"]),
            ("gpu_temp", "GPU TEMP", p["GREEN"]),
            ("cpu_load", "CPU", p["PURPLE"]),
            ("cpu_temp", "CPU TEMP", p["PURPLE"]),
            ("ram", "RAM", p["BLUE"]),
            ("vram", "VRAM", YELLOW)
        ]

        grid = tk.Frame(
            body,
            bg=bg,
            cursor=cursor
        )

        grid.pack(
            fill="both",
            expand=True
        )

        columns = (
            2 if options["layout"] == "Compact"
            else 1
        )

        index = 0

        for key, name, color in fields:

            if not options[key]:
                continue

            row = tk.Frame(
                grid,
                bg=bg,
                cursor=cursor
            )

            row.grid(
                row=index // columns,
                column=index % columns,
                sticky="w",
                padx=(0, 10),
                pady=1
            )

            # Название показателя
            title = tk.Label(
                row,
                text=name,
                bg=bg,
                fg=color,
                width=9,
                anchor="w",
                cursor=cursor,
                font=(
                    "Consolas",
                    options["font_size"],
                    "bold"
                )
            )

            title.pack(side="left")

            # Значение с динамическим цветом
            value = tk.Label(
                row,
                text="N/A",
                bg=bg,
                fg=GRAY,
                anchor="w",
                cursor=cursor,
                font=(
                    "Consolas",
                    options["font_size"],
                    "bold"
                )
            )

            value.pack(side="left")

            self.labels[key] = value

            index += 1

        if not self.labels:

            tk.Label(
                body,
                text="No metrics selected",
                bg=bg,
                fg=GRAY,
                cursor=cursor
            ).pack()

    # Применение настроек
    def apply_settings(self):

        options = self.options

        signature = tuple(
            options[key]
            for key in (
                "title",
                "fps",
                "frametime",
                "gpu_load",
                "gpu_temp",
                "cpu_load",
                "cpu_temp",
                "ram",
                "vram",
                "transparent",
                "font_size",
                "layout",
                "locked"
            )
        )

        if options["locked"]:

            self.drag_x = None
            self.drag_y = None

        if signature != self.signature:

            self.signature = signature
            self.build_content()

        self.attributes(
            "-topmost", options["topmost"]
        )

        self.attributes(
            "-alpha", options["opacity"] / 100
        )

        if os.name == "nt":

            self.attributes(
                "-transparentcolor",
                TRANSPARENT_COLOR
                if self.is_transparent()
                else ""
            )

        self.update_idletasks()

        self.move_to(
            options["x"],
            options["y"]
        )

        if self.winfo_ismapped():

            try:
                set_clickthrough(self, options)

            except OSError as error:

                print("Click-through:", error)
                return str(error)

        return None

    # Положение оверлея
    def move_to(self, x, y):

        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()

        x = max(
            0,
            min(
                int(x),
                self.winfo_screenwidth() - width
            )
        )

        y = max(
            0,
            min(
                int(y),
                self.winfo_screenheight() - height
            )
        )

        self.geometry(f"+{x}+{y}")

        self.options["x"] = x
        self.options["y"] = y

    # Начало перемещения
    def start_drag(self, event):

        if self.options["locked"]:
            return

        self.drag_x = (
            event.x_root - self.winfo_x()
        )

        self.drag_y = (
            event.y_root - self.winfo_y()
        )

    # Перемещение мышкой
    def drag(self, event):

        if self.options["locked"]:
            return

        if self.drag_x is None:
            return

        self.move_to(
            event.x_root - self.drag_x,
            event.y_root - self.drag_y
        )

    # Сохранение положения
    def finish_drag(self, event):

        if self.drag_x is None:
            return

        self.drag_x = None
        self.drag_y = None

        save_options(self.options)

    # ======================================
    # ОБНОВЛЕНИЕ ПОКАЗАТЕЛЕЙ И ЦВЕТОВ
    # ======================================

    def render(self, monitor, data, paused=False):

        # Числовые значения
        raw = {
            "fps": monitor.fps,
            "frametime": monitor.frametime,
            "gpu_load": None,
            "gpu_temp": None,
            "cpu_load": None,
            "cpu_temp": None,
            "ram": None,
            "vram": None
        }

        # Отображаемый текст
        values = {
            "fps": format_value(monitor.fps),
            "frametime": format_value(
                monitor.frametime, " ms", 2
            )
        }

        if data is not None:

            gpu = data["gpu"]

            raw.update({
                "gpu_load": gpu["usage"],
                "gpu_temp": gpu["temperature"],
                "cpu_load": data["cpu"],
                "cpu_temp": data["cpu_temperature"],
                "ram": data["ram"].percent
            })

            values.update({

                "gpu_load": format_value(
                    raw["gpu_load"], "%"
                ),

                "gpu_temp": format_value(
                    raw["gpu_temp"], "°C"
                ),

                "cpu_load": format_value(
                    raw["cpu_load"], "%"
                ),

                "cpu_temp": format_value(
                    raw["cpu_temp"], "°C"
                ),

                "ram": format_value(
                    raw["ram"], "%"
                )
            })

            # Видеопамять
            used = gpu["used"]
            total = gpu["total"]

            if is_valid(used):

                values["vram"] = (
                    tr('{0} GiB', Formatted(used / 1024, '.1f'))
                )

                if is_valid(total) and total > 0:

                    percent = used / total * 100

                    raw["vram"] = percent

                    values["vram"] = tr("{0} ({1})", values["vram"], quantity(percent, "%", 0))

        # Обновляем каждую цифру отдельно
        for key, label in self.labels.items():

            text = values.get(key, "N/A")

            color = metric_color(
                key, raw.get(key)
            )

            # При паузе аппаратные показатели
            # становятся серыми
            if paused and key not in (
                "fps", "frametime"
            ):

                text = tr("{0} *", tr(text))
                color = GRAY

            # Меняем только необходимые свойства
            if (
                label.cget("text") != resolve(text)
                or label.cget("fg") != color
            ):

                label.configure(
                    text=text,
                    fg=color
                )
