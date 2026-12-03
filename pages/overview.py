from core.i18n import Formatted, Literal, quantity, tr
from ui.localized import ctk, tk
from ui import theme
from ui.activity_chart import ActivityChart


def format_value(value, unit="", digits=1):
    if value is None:
        return tr("N/A")

    return quantity(value, unit, digits)


def format_speed(value):
    if value >= 1024**2:
        return tr('{0} MiB/s', Formatted(value / 1024 ** 2, '.2f'))

    return tr('{0} KiB/s', Formatted(value / 1024, '.1f'))


# Универсальная карточка оборудования
class MetricCard(ctk.CTkFrame):

    def __init__(
        self, parent, palette,
        title, accent, metrics
    ):
        super().__init__(
            parent,
            fg_color=palette["CARD"],
            corner_radius=18,
            border_width=1,
            border_color=palette["BORDER"]
        )

        self.p = palette
        self.accent = accent
        self.history = []
        self.value = None

        self.grid_columnconfigure(0, weight=1)

        self.label(
            self, title, 12, accent, True
        ).grid(
            row=0, column=0,
            columnspan=2,
            sticky="w",
            padx=18, pady=(16, 5)
        )

        self.value_label = self.label(
            self, "--", 34, bold=True
        )

        self.value_label.grid(
            row=1, column=0,
            sticky="w", padx=18
        )

        self.description = self.label(
            self, "Detecting hardware...",
            11, palette["MUTED"]
        )

        self.description.configure(
            wraplength=235,
            justify="left"
        )

        self.description.grid(
            row=2, column=0,
            sticky="w", padx=18
        )

        # Круговой индикатор
        self.ring = tk.Canvas(
            self,
            width=76,
            height=76,
            bg=palette["CARD"],
            highlightthickness=0
        )

        self.ring.grid(
            row=1, column=1,
            rowspan=2, padx=(0, 16)
        )

        # График
        self.chart = tk.Canvas(
            self,
            height=75,
            bg=palette["CARD"],
            highlightthickness=0
        )

        self.chart.grid(
            row=3, column=0,
            columnspan=2,
            sticky="ew",
            padx=18, pady=14
        )

        self.chart.bind(
            "<Configure>",
            lambda event: self.draw_chart()
        )

        # Разделитель
        ctk.CTkFrame(
            self,
            height=1,
            fg_color=palette["BORDER"]
        ).grid(
            row=4, column=0,
            columnspan=2,
            sticky="ew", padx=18
        )

        # Дополнительные показатели
        details = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        details.grid(
            row=5, column=0,
            columnspan=2,
            sticky="ew",
            padx=18, pady=10
        )

        details.grid_columnconfigure(0, weight=1)

        self.metrics = {}

        for index, name in enumerate(metrics):

            self.label(
                details, name,
                12, palette["MUTED"]
            ).grid(
                row=index, column=0,
                sticky="w", pady=2
            )

            value = self.label(
                details, "N/A", 12, bold=True
            )

            value.grid(
                row=index, column=1,
                sticky="e", pady=2
            )

            self.metrics[name] = value

        self.draw_ring()

    def label(
        self, parent, text,
        size, color=None, bold=False
    ):
        return ctk.CTkLabel(
            parent,
            text=text,
            text_color=color or self.p["TEXT"],
            font=(
                "Segoe UI",
                size,
                "bold" if bold else "normal"
            )
        )

    # Круговой график нагрузки
    def draw_ring(self):
        self.ring.delete("all")

        self.ring.create_oval(
            9, 9, 67, 67,
            outline=self.p["BORDER"],
            width=6
        )

        text = "N/A"

        if self.value is not None:

            value = max(0, min(100, self.value))
            text = quantity(value, "%", 0)

            if value >= 100:
                self.ring.create_oval(
                    9, 9, 67, 67,
                    outline=self.accent,
                    width=6
                )

            elif value > 0:
                self.ring.create_arc(
                    9, 9, 67, 67,
                    start=90,
                    extent=-value * 3.6,
                    style="arc",
                    outline=self.accent,
                    width=6
                )

        self.ring.create_text(
            38, 38,
            text=text,
            fill=self.accent,
            font=("Segoe UI", 12, "bold")
        )

    # История нагрузки
    def draw_chart(self):
        self.chart.delete("all")

        w = self.chart.winfo_width()
        h = self.chart.winfo_height()

        if w < 10 or h < 10:
            return

        for i in range(4):
            y = 5 + (h - 10) * i / 3

            self.chart.create_line(
                0, y, w, y,
                fill=self.p["BORDER"],
                dash=(3, 5)
            )

        step = (w - 10) / 59

        segments = []
        points = []

        for i, value in enumerate(self.history):

            if value is None:
                if points:
                    segments.append(points)
                    points = []
                continue

            value = max(0, min(100, value))

            x = w - 5 - (
                len(self.history) - 1 - i
            ) * step

            y = 5 + (
                1 - value / 100
            ) * (h - 10)

            points.extend([x, y])

        if points:
            segments.append(points)

        for points in segments:

            if len(points) >= 4:

                area = theme.blend(
                    self.p["CARD"],
                    self.accent,
                    0.15
                )

                self.chart.create_polygon(
                    [points[0], h - 5]
                    + points
                    + [points[-2], h - 5],
                    fill=area,
                    outline=""
                )

                self.chart.create_line(
                    *points,
                    fill=self.accent,
                    width=2
                )

            x, y = points[-2:]

            self.chart.create_oval(
                x - 2, y - 2,
                x + 2, y + 2,
                fill=self.accent,
                outline=""
            )

    # Обновление карточки
    def update_data(
        self, value, description,
        metrics, history
    ):
        self.value = value
        self.history = list(history)[-60:]

        self.value_label.configure(
            text=format_value(value, "%")
        )

        self.description.configure(
            text=description
        )

        for name, label in self.metrics.items():
            label.configure(
                text=metrics.get(name, "N/A")
            )

        self.draw_ring()
        self.draw_chart()


# Главная страница
class OverviewPage(ctk.CTkFrame):

    def __init__(self, parent, palette, navigate):
        super().__init__(
            parent,
            fg_color="transparent"
        )

        self.p = palette
        self.last_data = None
        self.last_history = None
        self.gpu_options = []

        self.scroll = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            scrollbar_button_color=palette["BORDER"],
            scrollbar_button_hover_color=palette["MUTED"]
        )

        self.scroll.pack(fill="both", expand=True)

        header = ctk.CTkFrame(self.scroll, fg_color=palette["CARD"], corner_radius=18,
                              border_width=1, border_color=palette["BORDER"])
        header.pack(fill="x", padx=6, pady=(2, 12))
        self.label(
            header,
            "Performance overview",
            30, bold=True
        ).pack(anchor="w", padx=18, pady=(12, 0))

        self.source = self.label(
            header,
            "Initializing hardware...",
            12, palette["MUTED"]
        )

        self.source.pack(
            anchor="w", padx=18, pady=(0, 8)
        )

        actions = ctk.CTkFrame(header, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(0, 14))
        for column, name in enumerate(("Processes", "Gaming", "Storage")):
            actions.grid_columnconfigure(column, weight=1, uniform="overview-actions")
            ctk.CTkButton(actions, text=name, height=32, width=0, corner_radius=8,
                          fg_color=palette["BUTTON"], hover_color=palette["HOVER"], text_color=palette["TEXT"],
                          command=lambda page=name: navigate(page)).grid(
                row=0, column=column, sticky="ew", padx=(0, 7) if column < 2 else 0
            )

        self.activity = ActivityChart(self.scroll, palette)
        self.activity.pack(fill="x", padx=6, pady=(0, 12))

        # Выбор видеокарты
        self.gpu_selector = ctk.CTkOptionMenu(
            self.scroll,
            values=["Detecting GPU..."],
            width=300,
            height=34,
            corner_radius=8,
            fg_color=palette["BUTTON"],
            button_color=palette["BORDER"],
            button_hover_color=palette["HOVER"],
            dropdown_fg_color=palette["CARD"],
            dropdown_hover_color=palette["HOVER"],
            text_color=palette["TEXT"],
            dropdown_text_color=palette["TEXT"],
            command=self.change_gpu
        )

        self.gpu_selector.pack(
            anchor="e",
            padx=6,
            pady=(0, 8)
        )

        # Контейнер карточек
        cards = ctk.CTkFrame(
            self.scroll,
            fg_color="transparent"
        )

        cards.pack(fill="x")

        for column in range(2):
            cards.grid_columnconfigure(
                column,
                weight=1,
                uniform="metrics"
            )

        self.cpu = MetricCard(
            cards, palette,
            "CPU / PROCESSOR",
            palette["PURPLE"],
            [
                "Temperature",
                "Frequency",
                "Power",
                "Cores / Threads"
            ]
        )

        self.gpu = MetricCard(
            cards, palette,
            "GPU / GRAPHICS",
            palette["GREEN"],
            [
                "Temperature",
                "Hotspot",
                "VRAM temperature",
                "VRAM usage",
                "Power",
                "Core clock",
                "Fan speed"
            ]
        )

        self.ram = MetricCard(
            cards, palette,
            "RAM / MEMORY",
            palette["BLUE"],
            ["Used", "Available", "Total"]
        )

        self.disk = MetricCard(
            cards, palette,
            "SYSTEM DRIVE",
            theme.YELLOW,
            ["Used", "Free", "Total"]
        )

        for index, card in enumerate([
            self.cpu, self.gpu,
            self.ram, self.disk
        ]):
            card.grid(
                row=index // 2,
                column=index % 2,
                sticky="nsew",
                padx=6, pady=6
            )

        # Сетевая активность
        network = ctk.CTkFrame(
            self.scroll,
            fg_color=palette["CARD"],
            corner_radius=18,
            border_width=1,
            border_color=palette["BORDER"]
        )

        network.pack(
            fill="x", padx=6, pady=(12, 6)
        )

        network.grid_columnconfigure(0, weight=1)
        network.grid_columnconfigure(1, weight=1)

        self.label(
            network,
            "NETWORK ACTIVITY",
            12,
            palette["MUTED"],
            True
        ).grid(
            row=0, column=0,
            columnspan=2,
            sticky="w",
            padx=18, pady=(16, 5)
        )

        self.download = self.label(
            network,
            "↓ 0 KiB/s",
            23, palette["GREEN"], True
        )

        self.download.grid(
            row=1, column=0,
            sticky="w", padx=18
        )

        self.upload = self.label(
            network,
            "↑ 0 KiB/s",
            23, palette["PURPLE"], True
        )

        self.upload.grid(
            row=1, column=1,
            sticky="w", padx=18
        )

        for index, name in enumerate([
            "Download", "Upload"
        ]):
            self.label(
                network, name,
                12, palette["MUTED"]
            ).grid(
                row=2, column=index,
                sticky="w",
                padx=18, pady=(0, 16)
            )

        self.system_info = self.label(
            self.scroll, "",
            12, palette["MUTED"]
        )

        self.system_info.pack(
            anchor="w", padx=8, pady=16
        )

    def label(
        self, parent, text,
        size, color=None, bold=False
    ):
        return ctk.CTkLabel(
            parent,
            text=text,
            text_color=color or self.p["TEXT"],
            font=(
                "Segoe UI",
                size,
                "bold" if bold else "normal"
            )
        )

    # Переключение видеокарт
    def change_gpu(self, choice):
        self.render(
            self.last_data,
            self.last_history
        )

    # Обновление показателей
    def render(self, data, history):

        if data is None or history is None:
            return

        self.last_data = data
        self.last_history = history

        self.source.configure(
            text=tr("Monitoring source: {0}", tr(data["source"]))
        )

        # CPU
        self.cpu.update_data(
            data["cpu"],
            Literal(data["cpu_name"]),
            {
                "Temperature": format_value(
                    data["cpu_temperature"], "°C"
                ),
                "Frequency": format_value(
                    data["cpu_frequency"], " GHz", 2
                ),
                "Power": format_value(
                    data["cpu_power"], " W"
                ),
                "Cores / Threads": (
                    f'{data["cores"]} / {data["threads"]}'
                )
            },
            history["cpu"]
        )

        # Список доступных GPU
        gpus = data["gpus"]

        options = [
            f'{i}: {gpu["name"]}'
            for i, gpu in enumerate(gpus)
        ]

        if options != self.gpu_options:
            previous = self.gpu_selector.get()

            self.gpu_options = options

            self.gpu_selector.configure(
                values=options or ["GPU unavailable"]
            )

            self.gpu_selector.set(
                previous if previous in options
                else options[0] if options
                else "GPU unavailable"
            )

        gpu = data["gpu"]
        gpu_history = history["gpu"]

        choice = self.gpu_selector.get()

        if choice in options:
            index = options.index(choice)
            gpu = gpus[index]

            gpu_history = data["gpu_histories"].get(
                choice, []
            )

        # Видеопамять
        vram = "N/A"

        if (
            gpu["used"] is not None
            and gpu["total"] is not None
        ):
            vram = (
                tr('{0} / {1} GiB', Formatted(gpu['used'] / 1024, '.1f'), Formatted(gpu['total'] / 1024, '.1f'))
            )

        # GPU
        self.gpu.update_data(
            gpu["usage"],
            Literal(gpu["name"]) if gpus else gpu["name"],
            {
                "Temperature": format_value(
                    gpu["temperature"], "°C"
                ),
                "Hotspot": format_value(
                    gpu["hotspot"], "°C"
                ),
                "VRAM temperature": format_value(
                    gpu["memory_temperature"], "°C"
                ),
                "VRAM usage": vram,
                "Power": format_value(
                    gpu["power"], " W"
                ),
                "Core clock": format_value(
                    gpu["clock"], " MHz", 0
                ),
                "Fan speed": format_value(
                    gpu["fan"], " RPM", 0
                )
            },
            gpu_history
        )

        # RAM
        ram = data["ram"]
        self.activity.update_samples(history["cpu"], gpu_history, history["ram"])

        self.ram.update_data(
            ram.percent,
            "Physical memory",
            {
                "Used": format_value(
                    (ram.total - ram.available) / 1024**3,
                    " GiB"
                ),
                "Available": format_value(
                    ram.available / 1024**3, " GiB"
                ),
                "Total": format_value(
                    ram.total / 1024**3, " GiB"
                )
            },
            history["ram"]
        )

        # Диск
        disk = data["disk"]

        self.disk.update_data(
            disk.percent if disk else None,
            tr('System drive: {0}', data['drive']),
            {
                "Used": format_value(
                    disk.used / 1024**3 if disk else None,
                    " GiB"
                ),
                "Free": format_value(
                    disk.free / 1024**3 if disk else None,
                    " GiB"
                ),
                "Total": format_value(
                    disk.total / 1024**3 if disk else None,
                    " GiB"
                )
            },
            history["disk"]
        )

        # Сеть
        network = data["network"]

        self.download.configure(
            text=tr("↓ {0}", format_speed(network["download"]))
        )

        self.upload.configure(
            text=tr("↑ {0}", format_speed(network["upload"]))
        )

        # Информация о системе
        days, remainder = divmod(data["uptime"], 86400)
        hours, remainder = divmod(remainder, 3600)
        minutes = remainder // 60

        self.system_info.configure(
            text=(
                tr('{0}  •  Uptime: {1}d {2}h {3}m', data['system'], days, hours, minutes)
            )
        )
