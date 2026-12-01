from core.i18n import Formatted, Literal, quantity, tr
from ui.localized import ctk, messagebox, tk
import psutil



def format_value(value, unit="", digits=0):
    if value is None:
        return tr("N/A")

    return quantity(value, unit, digits)


def format_time(seconds):
    hours, remainder = divmod(int(seconds), 3600)
    minutes, seconds = divmod(remainder, 60)

    return f"{hours:02}:{minutes:02}:{seconds:02}"


class GamingPage(ctk.CTkFrame):

    def __init__(self, parent, palette, monitor):
        super().__init__(parent, fg_color="transparent")

        self.p = palette
        self.monitor = monitor

        self.overlay = None
        self.overlay_label = None
        self.picker = None

        self.selected_game = monitor.game
        self.selected_pid = monitor.pid
        self.selected_created = monitor.target_created
        self.last_data = None
        self.paused = False

        self.metrics = {}
        self.hardware = {}

        self.scroll = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            scrollbar_button_color=palette["BORDER"],
            scrollbar_button_hover_color=palette["MUTED"]
        )

        self.scroll.pack(fill="both", expand=True)

        self.label(
            self.scroll, "Gaming", 32, bold=True
        ).pack(anchor="w")

        self.label(
            self.scroll,
            "Real-time gaming performance",
            13, palette["MUTED"]
        ).pack(anchor="w", pady=(0, 20))

        # Управление игровой сессией
        session = self.card(self.scroll)

        session.pack(fill="x", pady=(0, 14))
        session.grid_columnconfigure(0, weight=1)

        self.label(
            session,
            "GAME PROCESS",
            12, palette["MUTED"], True
        ).grid(
            row=0, column=0,
            sticky="w",
            padx=18, pady=(14, 5)
        )

        # Кнопка выбора процесса
        self.game_button = ctk.CTkButton(
            session,
            text=self.selected_game or "Select game...",
            height=42,
            anchor="w",
            corner_radius=9,
            fg_color=palette["BG"],
            hover_color=palette["HOVER"],
            border_width=1,
            border_color=palette["BORDER"],
            text_color=palette["TEXT"],
            command=self.open_process_picker
        )

        self.game_button.grid(
            row=1, column=0,
            sticky="ew",
            padx=18, pady=(0, 12)
        )

        self.session_button = ctk.CTkButton(
            session,
            text="Start session",
            height=42,
            width=140,
            fg_color=palette["ACTIVE"],
            hover_color=palette["HOVER"],
            text_color=palette["PURPLE"],
            command=self.toggle_session
        )

        self.session_button.grid(
            row=1, column=1,
            padx=(0, 18), pady=(0, 12)
        )

        self.status = self.label(
            session, "Ready", 12, palette["MUTED"]
        )

        self.status.grid(
            row=2, column=0,
            columnspan=2,
            sticky="w",
            padx=18, pady=(0, 8)
        )

        self.timer = self.label(
            session,
            "00:00:00",
            15, palette["PURPLE"], True
        )

        self.timer.grid(
            row=3, column=0,
            sticky="w",
            padx=18, pady=(0, 14)
        )

        # Карточки FPS
        grid = ctk.CTkFrame(
            self.scroll,
            fg_color="transparent"
        )

        grid.pack(fill="x")

        for column in range(2):
            grid.grid_columnconfigure(
                column, weight=1, uniform="fps"
            )

        items = [
            ("CURRENT FPS", palette["GREEN"]),
            ("FRAME TIME", palette["PURPLE"]),
            ("AVERAGE FPS", palette["BLUE"]),
            ("PEAK FPS", "#FBBF24")
        ]

        for i, (name, color) in enumerate(items):

            card = self.card(grid)

            card.grid(
                row=i // 2,
                column=i % 2,
                sticky="nsew",
                padx=5, pady=5
            )

            self.label(
                card, name, 12,
                palette["MUTED"], True
            ).pack(
                anchor="w",
                padx=18, pady=(15, 2)
            )

            value = self.label(
                card, "N/A", 34, color, True
            )

            value.pack(
                anchor="w",
                padx=18, pady=(0, 15)
            )

            self.metrics[name] = value

        # График FPS
        graph_card = self.card(self.scroll)

        graph_card.pack(
            fill="x", padx=5, pady=12
        )

        self.label(
            graph_card,
            "FPS HISTORY",
            12, palette["MUTED"], True
        ).pack(
            anchor="w",
            padx=18, pady=(14, 5)
        )

        self.graph = tk.Canvas(
            graph_card,
            height=100,
            bg=palette["CARD"],
            highlightthickness=0
        )

        self.graph.pack(
            fill="x",
            padx=18, pady=(0, 14)
        )

        self.graph.bind(
            "<Configure>",
            lambda event: self.draw_graph()
        )

        # Мониторинг оборудования
        telemetry = self.card(self.scroll)

        telemetry.pack(
            fill="x", padx=5, pady=(0, 12)
        )

        self.label(
            telemetry,
            "HARDWARE TELEMETRY",
            13, palette["MUTED"], True
        ).pack(
            anchor="w",
            padx=18, pady=(16, 5)
        )

        for name, color in [
            ("GPU", palette["GREEN"]),
            ("CPU", palette["PURPLE"]),
            ("RAM", palette["BLUE"]),
            ("VRAM", "#FBBF24")
        ]:

            row = ctk.CTkFrame(
                telemetry,
                fg_color="transparent"
            )

            row.pack(fill="x", padx=18, pady=7)
            row.grid_columnconfigure(1, weight=1)

            self.label(
                row, name, 13, color, True
            ).grid(
                row=0, column=0,
                sticky="w", padx=(0, 16)
            )

            bar = ctk.CTkProgressBar(
                row,
                height=8,
                fg_color=palette["BORDER"],
                progress_color=color
            )

            bar.grid(
                row=0, column=1, sticky="ew"
            )

            bar.set(0)

            value = self.label(row, "N/A", 12)

            value.grid(
                row=0, column=2, padx=(14, 0)
            )

            self.hardware[name] = (bar, value)

        # Кнопка оверлея
        self.overlay_button = ctk.CTkButton(
            self.scroll,
            text="Show performance overlay",
            height=42,
            corner_radius=10,
            fg_color=palette["ACTIVE"],
            hover_color=palette["HOVER"],
            text_color=palette["PURPLE"],
            command=self.toggle_overlay
        )

        self.overlay_button.pack(
            fill="x", padx=5, pady=(0, 8)
        )

        self.label(
            self.scroll,
            "Overlay supports windowed and borderless games.",
            11, palette["MUTED"]
        ).pack(
            anchor="w", padx=8, pady=(0, 12)
        )

        self.render(None)

    # Создание текста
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

    # Создание карточки
    def card(self, parent):

        return ctk.CTkFrame(
            parent,
            fg_color=self.p["CARD"],
            corner_radius=16,
            border_width=1,
            border_color=self.p["BORDER"]
        )

    # Получение списка запущенных процессов
    def get_processes(self):
        processes = []
        for process in psutil.process_iter(["name", "create_time"]):
            name = process.info["name"]
            if name and name.casefold().endswith(".exe"):
                processes.append((name, process.pid, process.info["create_time"]))
        return sorted(processes, key=lambda row: (row[0].casefold(), row[1]))

    def open_process_picker(self):

        if self.monitor.active:
            return

        if self.picker is not None:

            self.picker.lift()
            self.picker.focus_force()
            return

        p = self.p

        self.picker = ctk.CTkToplevel(self)

        window = self.picker

        window.title("Select game process")
        window.geometry("560x580")
        window.minsize(420, 400)
        window.configure(fg_color=p["BG"])
        window.transient(self.winfo_toplevel())

        self.label(
            window,
            "Select game",
            26, bold=True
        ).pack(
            anchor="w",
            padx=22, pady=(20, 2)
        )

        self.label(
            window,
            "Choose a running process",
            13, p["MUTED"]
        ).pack(
            anchor="w",
            padx=22, pady=(0, 16)
        )

        # Поиск
        search_frame = ctk.CTkFrame(
            window, fg_color="transparent"
        )

        search_frame.pack(fill="x", padx=22)

        search_var = tk.StringVar(master=window)

        search = ctk.CTkEntry(
            search_frame,
            textvariable=search_var,
            placeholder_text="Search processes...",
            height=40,
            fg_color=p["CARD"],
            border_color=p["BORDER"],
            text_color=p["TEXT"]
        )

        search.pack(
            side="left",
            fill="x",
            expand=True,
            padx=(0, 8)
        )

        # Контейнер списка
        list_frame = self.card(window)

        list_frame.pack(
            fill="both",
            expand=True,
            padx=22, pady=15
        )

        listbox = tk.Listbox(
            list_frame,
            bg=p["CARD"],
            fg=p["TEXT"],
            selectbackground=p["ACTIVE"],
            selectforeground=p["PURPLE"],
            font=("Segoe UI", 13),
            relief="flat",
            bd=0,
            highlightthickness=0,
            activestyle="none",
            exportselection=False
        )

        listbox.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(12, 0),
            pady=12
        )

        scrollbar = ctk.CTkScrollbar(
            list_frame,
            command=listbox.yview,
            button_color=p["BORDER"],
            button_hover_color=p["MUTED"]
        )

        scrollbar.pack(
            side="right",
            fill="y",
            padx=5, pady=8
        )

        listbox.configure(
            yscrollcommand=scrollbar.set
        )

        count = self.label(
            window,
            "Loading processes...",
            12, p["MUTED"]
        )

        count.pack(anchor="w", padx=22)

        all_processes = []
        visible_processes = []

        # Фильтрация списка
        def filter_processes(*args):

            query = search_var.get().strip().lower()

            listbox.delete(0, tk.END)

            visible_processes[:] = [
                (name, pid, created) for name, pid, created in all_processes
                if query in name.casefold() or query in str(pid)
            ]

            for index, (name, pid, _) in enumerate(visible_processes):
                listbox.insert(tk.END, f"{name}  (PID {pid})")

                if index % 2 == 1:
                    listbox.itemconfigure(
                        index,
                        background=p["SIDEBAR"]
                    )

                if pid == self.selected_pid:
                    listbox.selection_set(index)
                    listbox.see(index)

            count.configure(
                text=tr('{0} processes found', len(visible_processes))
            )

        # Обновление процессов
        def refresh():

            all_processes.clear()
            all_processes.extend(self.get_processes())

            filter_processes()

        ctk.CTkButton(
            search_frame,
            text="Refresh",
            width=90,
            height=40,
            fg_color=p["BUTTON"],
            hover_color=p["HOVER"],
            text_color=p["TEXT"],
            command=refresh
        ).pack(side="right")

        # Выбираем выделенный процесс
        def select_process(event=None):

            selection = listbox.curselection()

            if not selection:
                return

            self.selected_game, self.selected_pid, self.selected_created = visible_processes[selection[0]]

            self.game_button.configure(
                text=Literal(self.selected_game)
            )

            self.close_picker()

        search_var.trace_add(
            "write", filter_processes
        )

        listbox.bind(
            "<Double-Button-1>", select_process
        )

        listbox.bind("<Return>", select_process)

        window.bind(
            "<Escape>",
            lambda event: self.close_picker()
        )

        window.protocol(
            "WM_DELETE_WINDOW",
            self.close_picker
        )

        # Нижние кнопки
        footer = ctk.CTkFrame(
            window, fg_color="transparent"
        )

        footer.pack(
            fill="x", padx=22, pady=18
        )

        ctk.CTkButton(
            footer,
            text="Cancel",
            height=40,
            fg_color=p["BUTTON"],
            hover_color=p["HOVER"],
            text_color=p["TEXT"],
            command=self.close_picker
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="Select process",
            height=40,
            fg_color=p["ACTIVE"],
            hover_color=p["HOVER"],
            text_color=p["PURPLE"],
            command=select_process
        ).pack(side="right")

        refresh()

        window.lift()
        search.focus_set()

    # Закрытие окна выбора
    def close_picker(self):

        if self.picker is not None:

            self.picker.destroy()
            self.picker = None

    # Начало и завершение сессии
    def toggle_session(self):

        if self.monitor.active:

            self.monitor.stop()

        else:

            if not self.selected_game:

                messagebox.showwarning(
                    "Select game",
                    "Choose a running process first.",
                    parent=self.winfo_toplevel()
                )

                return

            self.close_picker()

            self.monitor.start(self.selected_game, self.selected_pid, self.selected_created)

        self.render(self.last_data, self.paused)

    # Рисование FPS-графика
    def draw_graph(self):

        self.graph.delete("all")

        w = self.graph.winfo_width()
        h = self.graph.winfo_height()

        if w < 20 or h < 20:
            return

        values = list(self.monitor.history)

        valid = [
            value for value in values
            if value is not None
        ]

        maximum = max([60] + valid) * 1.1

        for i in range(5):

            y = 5 + (h - 10) * i / 4

            self.graph.create_line(
                0, y, w, y,
                fill=self.p["BORDER"],
                dash=(3, 5)
            )

        points = []

        for i, value in enumerate(values):

            if value is None:

                if len(points) >= 4:
                    self.graph.create_line(
                        *points,
                        fill=self.p["GREEN"],
                        width=2
                    )

                points = []
                continue

            x = w - 5 - (
                len(values) - 1 - i
            ) * (w - 10) / 119

            y = h - 5 - (
                value / maximum
            ) * (h - 10)

            points.extend([x, y])

        if len(points) >= 4:

            self.graph.create_line(
                *points,
                fill=self.p["GREEN"],
                width=2
            )

        elif not valid:

            self.graph.create_text(
                w / 2, h / 2,
                text="Waiting for FPS data",
                fill=self.p["MUTED"],
                font=("Segoe UI", 11)
            )

    # Обновление аппаратных показателей
    def set_hardware(self, name, percent, text):

        bar, label = self.hardware[name]

        bar.set(
            max(0, min(1, percent / 100))
            if percent is not None else 0
        )

        label.configure(text=text)

    # Обновление игровой страницы
    def render(self, data, paused=False):

        self.last_data = data
        self.paused = paused

        m = self.monitor

        self.metrics["CURRENT FPS"].configure(
            text=format_value(m.fps)
        )

        self.metrics["FRAME TIME"].configure(
            text=format_value(m.frametime, " ms", 2)
        )

        self.metrics["AVERAGE FPS"].configure(
            text=format_value(m.average)
        )

        self.metrics["PEAK FPS"].configure(
            text=format_value(m.peak)
        )

        self.timer.configure(
            text=format_time(m.elapsed)
        )

        status = m.status

        if paused:
            status = tr("{0} | {1}", tr(status), tr("Hardware paused"))

        self.status.configure(text=status)

        self.session_button.configure(
            text=(
                "Stop session"
                if m.active else "Start session"
            )
        )

        self.game_button.configure(
            text=Literal(self.selected_game) if self.selected_game else "Select game...",
            state="disabled" if m.active else "normal"
        )

        if data is not None:

            gpu = data["gpu"]
            ram = data["ram"]

            self.set_hardware(
                "CPU",
                data["cpu"],
                tr("{0}  |  {1}", format_value(data["cpu"], "%", 1),
                   format_value(data["cpu_temperature"], "°C"))
            )

            self.set_hardware(
                "GPU",
                gpu["usage"],
                tr("{0}  |  {1}", format_value(gpu["usage"], "%", 1),
                   format_value(gpu["temperature"], "°C"))
            )

            self.set_hardware(
                "RAM",
                ram.percent,
                format_value(ram.percent, "%", 1)
            )

            used = gpu["used"]
            total = gpu["total"]

            if used is not None and total:

                self.set_hardware(
                    "VRAM",
                    used / total * 100,
                    tr('{0} / {1} GiB', Formatted(used / 1024, '.1f'), Formatted(total / 1024, '.1f'))
                )

            else:

                self.set_hardware(
                    "VRAM", None, "N/A"
                )

        self.draw_graph()
        self.update_overlay()

    # Открытие игрового оверлея
    def toggle_overlay(self):

        if self.overlay is not None:

            self.close_overlay()
            return

        self.overlay = tk.Toplevel(self)

        self.overlay.overrideredirect(True)
        self.overlay.attributes("-topmost", True)
        self.overlay.attributes("-alpha", 0.94)

        self.overlay.configure(bg=self.p["CARD"])
        self.overlay.geometry("255x190+30+70")

        header = tk.Frame(
            self.overlay,
            bg=self.p["SIDEBAR"]
        )

        header.pack(fill="x")

        title = tk.Label(
            header,
            text="MOONSLIDE",
            bg=self.p["SIDEBAR"],
            fg=self.p["PURPLE"],
            font=("Segoe UI", 11, "bold")
        )

        title.pack(
            side="left", padx=12, pady=8
        )

        tk.Button(
            header,
            text="×",
            bg=self.p["SIDEBAR"],
            fg=self.p["TEXT"],
            relief="flat",
            bd=0,
            command=self.close_overlay
        ).pack(side="right", padx=8)

        self.overlay_label = tk.Label(
            self.overlay,
            text="",
            justify="left",
            anchor="nw",
            bg=self.p["CARD"],
            fg=self.p["TEXT"],
            font=("Consolas", 11)
        )

        self.overlay_label.pack(
            fill="both",
            expand=True,
            padx=12, pady=7
        )

        for widget in (header, title):

            widget.bind(
                "<Button-1>", self.start_drag
            )

            widget.bind(
                "<B1-Motion>", self.drag_overlay
            )

        self.overlay.bind(
            "<Escape>",
            lambda event: self.close_overlay()
        )

        self.overlay_button.configure(
            text="Hide performance overlay"
        )

        self.update_overlay()

    # Перемещение оверлея
    def start_drag(self, event):

        self.drag_x = (
            event.x_root - self.overlay.winfo_x()
        )

        self.drag_y = (
            event.y_root - self.overlay.winfo_y()
        )

    def drag_overlay(self, event):

        x = event.x_root - self.drag_x
        y = event.y_root - self.drag_y

        self.overlay.geometry(f"{x:+d}{y:+d}")

    # Обновление оверлея
    def update_overlay(self):

        if self.overlay is None:
            return

        m = self.monitor

        lines = [
            "FPS   " + format_value(m.fps),
            "TIME  " + format_value(
                m.frametime, " ms", 2
            )
        ]

        data = self.last_data

        if data is not None:

            gpu = data["gpu"]

            lines.extend([
                "GPU   "
                + format_value(gpu["usage"], "%")
                + "  "
                + format_value(gpu["temperature"], "°C"),

                "CPU   "
                + format_value(data["cpu"], "%")
                + "  "
                + format_value(
                    data["cpu_temperature"], "°C"
                ),

                "RAM   "
                + format_value(
                    data["ram"].percent, "%"
                )
            ])

        if self.paused:
            lines.append("Hardware paused")

        self.overlay_label.configure(
            text="\n".join(lines)
        )

    # Закрытие оверлея
    def close_overlay(self):

        if self.overlay is not None:

            self.overlay.destroy()
            self.overlay = None
            self.overlay_label = None

        self.overlay_button.configure(
            text="Show performance overlay"
        )

    # Очистка окон при закрытии страницы
    def destroy(self):

        self.close_picker()

        if self.overlay is not None:

            self.overlay.destroy()
            self.overlay = None

        super().destroy()
