from core.i18n import Literal, quantity, tr
from ui.localized import ctk, messagebox, tk
import os


from core.storage import (
    format_size,
    format_speed
)


RED = "#FF626E"
YELLOW = "#FBBF24"
GREEN = "#58D6A0"


# Smart Colors для накопителей
def usage_color(value):

    if value >= 90:
        return RED

    if value >= 75:
        return YELLOW

    return GREEN


def temperature_color(value, muted):

    if value is None:
        return muted

    if value >= 70:
        return RED

    if value >= 55:
        return YELLOW

    return GREEN


def life_color(value, muted):

    if value is None:
        return muted

    if value <= 10:
        return RED

    if value <= 25:
        return YELLOW

    return GREEN


class StoragePage(ctk.CTkFrame):

    def __init__(self, parent, palette, monitor):

        super().__init__(
            parent,
            fg_color="transparent"
        )

        self.p = palette
        self.monitor = monitor

        self.version = -1

        self.volume_cards = {}
        self.physical_cards = {}

        self.read_history = []
        self.write_history = []

        self.scroll = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            scrollbar_button_color=palette["BORDER"],
            scrollbar_button_hover_color=palette["MUTED"]
        )

        self.scroll.pack(fill="both", expand=True)

        # Заголовок
        self.label(
            self.scroll,
            "Storage",
            32,
            bold=True
        ).pack(anchor="w")

        self.label(
            self.scroll,
            "Monitor your drives and storage space",
            13,
            palette["MUTED"]
        ).pack(anchor="w", pady=(0, 20))

        # Общий объём накопителей
        summary = ctk.CTkFrame(
            self.scroll,
            fg_color="transparent"
        )

        summary.pack(fill="x")

        for column in range(2):

            summary.grid_columnconfigure(
                column,
                weight=1,
                uniform="summary"
            )

        self.total_label = self.summary_card(
            summary,
            0,
            "TOTAL CAPACITY",
            palette["TEXT"]
        )

        self.free_label = self.summary_card(
            summary,
            1,
            "AVAILABLE SPACE",
            palette["GREEN"]
        )

        # Живая активность дисков
        activity = self.card(self.scroll)

        activity.pack(
            fill="x",
            padx=5,
            pady=12
        )

        self.label(
            activity,
            "LIVE DISK ACTIVITY",
            12,
            palette["MUTED"],
            True
        ).pack(
            anchor="w",
            padx=18,
            pady=(16, 8)
        )

        speeds = ctk.CTkFrame(
            activity,
            fg_color="transparent"
        )

        speeds.pack(fill="x", padx=18)

        speeds.grid_columnconfigure(0, weight=1)
        speeds.grid_columnconfigure(1, weight=1)

        self.read_label = self.label(
            speeds,
            "N/A",
            26,
            palette["GREEN"],
            True
        )

        self.read_label.grid(
            row=0, column=0,
            sticky="w"
        )

        self.write_label = self.label(
            speeds,
            "N/A",
            26,
            palette["PURPLE"],
            True
        )

        self.write_label.grid(
            row=0, column=1,
            sticky="w"
        )

        self.label(
            speeds,
            "Read speed",
            12,
            palette["MUTED"]
        ).grid(
            row=1, column=0,
            sticky="w"
        )

        self.label(
            speeds,
            "Write speed",
            12,
            palette["MUTED"]
        ).grid(
            row=1, column=1,
            sticky="w"
        )

        # График активности
        self.graph = tk.Canvas(
            activity,
            height=110,
            bg=palette["CARD"],
            highlightthickness=0
        )

        self.graph.pack(
            fill="x",
            padx=18,
            pady=(15, 8)
        )

        self.graph.bind(
            "<Configure>",
            lambda event: self.draw_graph()
        )

        self.scale_label = self.label(
            activity,
            "LAST 60 SAMPLES",
            10,
            palette["MUTED"]
        )

        self.scale_label.pack(
            anchor="w",
            padx=18,
            pady=(0, 14)
        )

        # Логические разделы
        self.label(
            self.scroll,
            "Local volumes",
            21,
            bold=True
        ).pack(
            anchor="w",
            padx=5,
            pady=(16, 8)
        )

        self.volume_container = ctk.CTkFrame(
            self.scroll,
            fg_color="transparent"
        )

        self.volume_container.pack(fill="x")

        self.volume_empty = self.label(
            self.volume_container,
            "Detecting volumes...",
            13,
            palette["MUTED"]
        )

        self.volume_empty.pack(
            anchor="w",
            padx=8,
            pady=8
        )

        # Физические накопители
        self.label(
            self.scroll,
            "Physical drives",
            21,
            bold=True
        ).pack(
            anchor="w",
            padx=5,
            pady=(20, 2)
        )

        self.label(
            self.scroll,
            "Hardware sensors and estimated endurance",
            12,
            palette["MUTED"]
        ).pack(
            anchor="w",
            padx=5,
            pady=(0, 10)
        )

        self.physical_container = ctk.CTkFrame(
            self.scroll,
            fg_color="transparent"
        )

        self.physical_container.pack(fill="x")

        self.physical_empty = self.label(
            self.physical_container,
            "Waiting for hardware sensors...",
            13,
            palette["MUTED"]
        )

        self.physical_empty.pack(
            anchor="w",
            padx=8,
            pady=8
        )

        # Статус мониторинга
        self.status = self.label(
            self.scroll,
            "Initializing storage monitor...",
            12,
            palette["MUTED"]
        )

        self.status.pack(
            anchor="w",
            padx=8,
            pady=20
        )

    # Создание текста
    def label(
        self, parent, text,
        size=14, color=None, bold=False
    ):

        return ctk.CTkLabel(
            parent,
            text=text,
            font=(
                "Segoe UI",
                size,
                "bold" if bold else "normal"
            ),
            text_color=color or self.p["TEXT"]
        )

    # Создание карточки
    def card(self, parent):

        return ctk.CTkFrame(
            parent,
            fg_color=self.p["CARD"],
            corner_radius=18,
            border_width=1,
            border_color=self.p["BORDER"]
        )

    # Карточки общей ёмкости
    def summary_card(
        self, parent, column, title, color
    ):

        card = self.card(parent)

        card.grid(
            row=0,
            column=column,
            sticky="nsew",
            padx=5,
            pady=5
        )

        self.label(
            card,
            title,
            12,
            self.p["MUTED"],
            True
        ).pack(
            anchor="w",
            padx=18,
            pady=(16, 3)
        )

        value = self.label(
            card,
            "N/A",
            30,
            color,
            True
        )

        value.pack(
            anchor="w",
            padx=18,
            pady=(0, 16)
        )

        return value

    # Открытие диска в проводнике
    def open_drive(self, path):

        try:
            os.startfile(path)

        except (OSError, AttributeError) as error:

            messagebox.showerror(
                "Cannot open drive",
                str(error),
                parent=self.winfo_toplevel()
            )

    # Создание карточки раздела
    def create_volume_card(self, drive):

        card = self.card(self.volume_container)

        card.pack(
            fill="x",
            padx=5,
            pady=6
        )

        card.grid_columnconfigure(0, weight=1)

        name = self.label(
            card,
            drive["name"],
            21,
            bold=True
        )

        name.grid(
            row=0, column=0,
            sticky="w",
            padx=18,
            pady=(16, 0)
        )

        percent = self.label(
            card,
            "0%",
            26,
            GREEN,
            True
        )

        percent.grid(
            row=0, column=1,
            rowspan=2,
            sticky="e",
            padx=18
        )

        filesystem = self.label(
            card,
            drive["filesystem"],
            12,
            self.p["MUTED"]
        )

        filesystem.grid(
            row=1, column=0,
            sticky="w",
            padx=18
        )

        bar = ctk.CTkProgressBar(
            card,
            height=9,
            fg_color=self.p["BORDER"],
            progress_color=GREEN
        )

        bar.grid(
            row=2, column=0,
            columnspan=2,
            sticky="ew",
            padx=18,
            pady=16
        )

        bar.set(0)

        details = self.label(
            card,
            "",
            12,
            self.p["MUTED"]
        )

        details.configure(
            justify="left"
        )

        details.grid(
            row=3, column=0,
            sticky="w",
            padx=18,
            pady=(0, 16)
        )

        ctk.CTkButton(
            card,
            text="Open drive",
            width=110,
            height=34,
            corner_radius=8,
            fg_color=self.p["ACTIVE"],
            hover_color=self.p["HOVER"],
            text_color=self.p["PURPLE"],
            command=lambda path=drive["path"]: (
                self.open_drive(path)
            )
        ).grid(
            row=3, column=1,
            sticky="e",
            padx=18,
            pady=(0, 16)
        )

        return {
            "card": card,
            "name": name,
            "percent": percent,
            "filesystem": filesystem,
            "bar": bar,
            "details": details
        }

    # Обновление разделов
    def render_volumes(self, volumes):

        paths = {
            drive["path"] for drive in volumes
        }

        # Удаляем карточки отключённых дисков
        for path in list(self.volume_cards):

            if path not in paths:

                self.volume_cards[path]["card"].destroy()
                del self.volume_cards[path]

        if not volumes:

            self.volume_empty.configure(
                text="No accessible volumes"
            )

            self.volume_empty.pack(
                anchor="w",
                padx=8,
                pady=8
            )

            return

        self.volume_empty.pack_forget()

        for drive in volumes:

            path = drive["path"]

            if path not in self.volume_cards:

                self.volume_cards[path] = (
                    self.create_volume_card(drive)
                )

            widgets = self.volume_cards[path]

            value = drive["percent"]
            color = usage_color(value)

            widgets["name"].configure(
                text=Literal(drive["name"])
            )

            widgets["filesystem"].configure(
                text=drive["filesystem"]
            )

            widgets["percent"].configure(
                text=quantity(value, "%"),
                text_color=color
            )

            widgets["bar"].configure(
                progress_color=color
            )

            widgets["bar"].set(
                max(0, min(1, value / 100))
            )

            widgets["details"].configure(
                text=(
                    tr('{0} free\n{1} used / {2} total', format_size(drive['free']), format_size(drive['used']), format_size(drive['total']))
                )
            )

    # Карточка физического накопителя
    def create_physical_card(self, drive):

        card = self.card(
            self.physical_container
        )

        card.pack(
            fill="x",
            padx=5,
            pady=6
        )

        card.grid_columnconfigure(0, weight=1)
        card.grid_columnconfigure(1, weight=1)

        name = self.label(
            card,
            drive["name"],
            17,
            bold=True
        )

        name.configure(
            wraplength=500,
            justify="left"
        )

        name.grid(
            row=0, column=0,
            columnspan=2,
            sticky="w",
            padx=18,
            pady=(16, 12)
        )

        temperature = self.label(
            card,
            "N/A",
            25,
            bold=True
        )

        temperature.grid(
            row=1, column=0,
            sticky="w",
            padx=18
        )

        life = self.label(
            card,
            "N/A",
            25,
            bold=True
        )

        life.grid(
            row=1, column=1,
            sticky="w",
            padx=18
        )

        for column, title in enumerate([
            "Temperature",
            "Estimated remaining life"
        ]):

            self.label(
                card,
                title,
                12,
                self.p["MUTED"]
            ).grid(
                row=2,
                column=column,
                sticky="w",
                padx=18,
                pady=(0, 16)
            )

        return {
            "card": card,
            "name": name,
            "temperature": temperature,
            "life": life
        }

    # Обновление физических накопителей
    def render_physical(self, drives):

        keys = {
            drive["id"] for drive in drives
        }

        for key in list(self.physical_cards):

            if key not in keys:

                self.physical_cards[key]["card"].destroy()
                del self.physical_cards[key]

        if not drives:

            self.physical_empty.configure(
                text="Hardware sensors unavailable"
            )

            self.physical_empty.pack(
                anchor="w",
                padx=8,
                pady=8
            )

            return

        self.physical_empty.pack_forget()

        for drive in drives:

            key = drive["id"]

            if key not in self.physical_cards:

                self.physical_cards[key] = (
                    self.create_physical_card(drive)
                )

            widgets = self.physical_cards[key]

            temperature = drive["temperature"]
            life = drive["life"]

            widgets["name"].configure(
                text=Literal(drive["name"])
            )

            widgets["temperature"].configure(
                text=(
                    quantity(temperature, "°C", 0)
                    if temperature is not None
                    else "N/A"
                ),
                text_color=temperature_color(
                    temperature,
                    self.p["MUTED"]
                )
            )

            widgets["life"].configure(
                text=(
                    quantity(life, "%", 0)
                    if life is not None
                    else "N/A"
                ),
                text_color=life_color(
                    life,
                    self.p["MUTED"]
                )
            )

    # Рисование графика скорости
    def draw_graph(self):

        self.graph.delete("all")

        w = self.graph.winfo_width()
        h = self.graph.winfo_height()

        if w < 20 or h < 20:
            return

        values = [
            value
            for value in (
                self.read_history
                + self.write_history
            )
            if value is not None
        ]

        maximum = max(
            [1024**2] + values
        ) * 1.1

        for i in range(5):

            y = 5 + (h - 10) * i / 4

            self.graph.create_line(
                0, y, w, y,
                fill=self.p["BORDER"],
                dash=(3, 5)
            )

        for history, color in [
            (self.read_history, self.p["GREEN"]),
            (self.write_history, self.p["PURPLE"])
        ]:

            points = []

            for i, value in enumerate(history):

                if value is None:

                    if len(points) >= 4:

                        self.graph.create_line(
                            *points,
                            fill=color,
                            width=2
                        )

                    points = []
                    continue

                x = w - 5 - (
                    len(history) - 1 - i
                ) * (w - 10) / 59

                y = h - 5 - (
                    value / maximum
                ) * (h - 10)

                points.extend([x, y])

            if len(points) >= 4:

                self.graph.create_line(
                    *points,
                    fill=color,
                    width=2
                )

            if points:

                x, y = points[-2:]

                self.graph.create_oval(
                    x - 2, y - 2,
                    x + 2, y + 2,
                    fill=color,
                    outline=""
                )

        self.scale_label.configure(
            text=(
                tr('LAST 60 SAMPLES  /  0 - {0}', format_speed(maximum))
            )
        )

    # Обновление страницы
    def render(self, paused=False):

        data = self.monitor.snapshot

        if paused:

            self.status.configure(
                text="Monitoring paused",
                text_color=self.p["MUTED"]
            )

            return

        if data["version"] == self.version:
            return

        self.version = data["version"]

        if data["version"] == 0:
            return

        if data["error"]:

            self.status.configure(
                text="Storage update failed",
                text_color=RED
            )

            return

        self.total_label.configure(
            text=(
                format_size(data["total"])
                if data["volumes"] else "N/A"
            )
        )

        self.free_label.configure(
            text=(
                format_size(data["free"])
                if data["volumes"] else "N/A"
            )
        )

        self.read_label.configure(
            text=format_speed(data["read"])
        )

        self.write_label.configure(
            text=format_speed(data["write"])
        )

        self.read_history = data["read_history"]
        self.write_history = data["write_history"]

        self.render_volumes(
            data["volumes"]
        )

        self.render_physical(
            data["physical"]
        )

        self.draw_graph()

        self.status.configure(
            text=(
                tr('{0} volumes  •  {1} physical drives', len(data['volumes']), len(data['physical']))
            ),
            text_color=self.p["MUTED"]
        )
