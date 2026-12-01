from core.i18n import Formatted, Literal, count, quantity, tr
from ui.localized import ctk, filedialog, messagebox, tk, ttk
import os
import queue
import threading


from core.storage import format_size
from core.storage_analyzer import scan_folder
from pages.cleaner import SmartCleanerWindow
from pages.duplicates import DuplicateWindow
from pages.large_files import LargeFilesWindow
from pages.storage_base import StoragePage as BaseStoragePage


# ==========================================
# STORAGE ANALYZER
# ==========================================

class AnalyzerWindow(ctk.CTkToplevel):

    def __init__(self, parent, palette):

        super().__init__(parent)

        self.p = palette

        self.title("MoonSlide - Storage Analyzer")
        self.geometry("900x750")
        self.minsize(720, 670)
        self.configure(fg_color=palette["BG"])

        self.path = None
        self.result = None

        self.running = False
        self.closing = False

        self.cancel = threading.Event()
        self.events = queue.SimpleQueue()
        self.timer = None

        self.colors = [
            palette["PURPLE"],
            palette["BLUE"],
            palette["GREEN"],
            "#FBBF24",
            "#F87171",
            "#64748B"
        ]

        self.protocol(
            "WM_DELETE_WINDOW",
            self.destroy
        )

        self.build_interface()

        self.timer = self.after(
            150, self.poll_events
        )

    # Создание текста
    def label(
        self, parent, text,
        size=13, color=None, bold=False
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
            corner_radius=12
        )

    # Создание кнопки
    def button(self, parent, text, command):

        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            height=36,
            corner_radius=8,
            fg_color=self.p["ACTIVE"],
            hover_color=self.p["HOVER"],
            text_color=self.p["PURPLE"]
        )

    # ======================================
    # ИНТЕРФЕЙС АНАЛИЗАТОРА
    # ======================================

    def build_interface(self):

        p = self.p

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        # Заголовок
        self.label(
            self,
            "Storage Analyzer",
            26,
            bold=True
        ).grid(
            row=0,
            column=0,
            sticky="w",
            padx=24,
            pady=(14, 0)
        )

        self.label(
            self,
            "Discover what takes up your storage space",
            13,
            p["MUTED"]
        ).grid(
            row=1,
            column=0,
            sticky="w",
            padx=24,
            pady=(0, 8)
        )

        # Панель выбора папки
        toolbar = self.card(self)

        toolbar.grid(
            row=2,
            column=0,
            sticky="ew",
            padx=24,
            pady=5
        )

        toolbar.grid_columnconfigure(
            0, weight=1
        )

        self.path_label = self.label(
            toolbar,
            "Select a drive or folder...",
            13,
            p["MUTED"]
        )

        self.path_label.configure(
            wraplength=400,
            justify="left"
        )

        self.path_label.grid(
            row=0,
            column=0,
            sticky="w",
            padx=16,
            pady=10
        )

        self.browse_button = self.button(
            toolbar,
            "Browse",
            self.choose_folder
        )

        self.browse_button.grid(
            row=0,
            column=1,
            padx=8
        )
        self.browse_button.configure(fg_color=p["BUTTON"], text_color=p["TEXT"])

        self.scan_button = self.button(
            toolbar,
            "Analyze",
            self.start_scan
        )

        self.scan_button.grid(
            row=0,
            column=2,
            padx=(0, 14)
        )

        self.scan_button.configure(
            state="disabled"
        )

        # Карточка диаграммы
        summary = self.card(self)

        summary.grid(
            row=3,
            column=0,
            sticky="ew",
            padx=24,
            pady=10
        )

        summary.grid_columnconfigure(
            1, weight=1
        )

        self.chart = tk.Canvas(
            summary,
            width=152,
            height=152,
            bg=p["CARD"],
            highlightthickness=0
        )

        self.chart.grid(
            row=0,
            column=0,
            padx=15,
            pady=12
        )

        self.legend = ctk.CTkFrame(
            summary,
            fg_color="transparent"
        )

        self.legend.grid(
            row=0,
            column=1,
            sticky="nsew",
            padx=(0, 18),
            pady=12
        )

        self.draw_chart()

        # Таблица найденных папок
        table_card = self.card(self)

        table_card.grid(
            row=4,
            column=0,
            sticky="nsew",
            padx=24,
            pady=5
        )

        table_card.grid_columnconfigure(
            0, weight=1
        )

        table_card.grid_rowconfigure(
            0, weight=1
        )

        style = ttk.Style(self)

        style.theme_use("clam")

        style.configure(
            "Analyzer.Treeview",
            background=p["CARD"],
            fieldbackground=p["CARD"],
            foreground=p["TEXT"],
            borderwidth=0,
            rowheight=36,
            font=("Segoe UI", 11)
        )

        style.configure(
            "Analyzer.Treeview.Heading",
            background=p["CARD"],
            foreground=p["MUTED"],
            padding=8,
            relief="flat",
            font=("Segoe UI", 11, "bold")
        )

        style.map(
            "Analyzer.Treeview",
            background=[
                ("selected", p["ACTIVE"])
            ],
            foreground=[
                ("selected", p["TEXT"])
            ]
        )

        self.table = ttk.Treeview(
            table_card,
            columns=(
                "name",
                "size",
                "percent",
                "files"
            ),
            show="headings",
            selectmode="browse",
            style="Analyzer.Treeview"
        )

        self.table.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(10, 0),
            pady=10
        )

        columns = [
            ("name", "Folder", 260, "w"),
            ("size", "Size", 110, "e"),
            ("percent", "Share", 80, "e"),
            ("files", "Files", 100, "e")
        ]

        for key, name, width, anchor in columns:

            self.table.heading(
                key,
                text=name
            )

            self.table.column(
                key,
                width=width,
                anchor=anchor,
                stretch=(key == "name")
            )

        self.table.tag_configure(
            "odd",
            background=p["SIDEBAR"]
        )

        scrollbar = ctk.CTkScrollbar(
            table_card,
            command=self.table.yview,
            button_color=p["BORDER"],
            button_hover_color=p["MUTED"]
        )

        scrollbar.grid(
            row=0,
            column=1,
            sticky="ns",
            padx=5,
            pady=10
        )

        self.table.configure(
            yscrollcommand=scrollbar.set
        )

        self.table.bind(
            "<Double-Button-1>",
            lambda event: self.open_folder()
        )

        # Нижние кнопки
        footer = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        footer.grid(
            row=5,
            column=0,
            sticky="ew",
            padx=24,
            pady=10
        )

        self.open_button = self.button(
            footer,
            "Open folder",
            self.open_folder
        )

        self.open_button.pack(side="left")

        self.deep_button = self.button(
            footer,
            "Analyze selected",
            self.analyze_selected
        )

        self.deep_button.pack(
            side="left",
            padx=8
        )
        self.deep_button.configure(fg_color=p["BUTTON"], text_color=p["TEXT"])

        self.stop_button = self.button(
            footer,
            "Stop scan",
            self.stop_scan
        )

        self.stop_button.configure(
            fg_color="#492832",
            hover_color="#693440",
            text_color="#F87171",
            state="disabled"
        )

        self.stop_button.pack(side="right")

        self.open_button.configure(
            state="disabled"
        )

        self.deep_button.configure(
            state="disabled"
        )

        # Индикатор сканирования
        self.progress = ctk.CTkProgressBar(
            self,
            height=7,
            mode="determinate",
            progress_color=p["PURPLE"],
            fg_color=p["BORDER"]
        )

        self.progress.grid(
            row=6,
            column=0,
            sticky="ew",
            padx=24,
            pady=5
        )

        self.progress.set(0)

        self.status = self.label(
            self,
            "Ready to analyze",
            12,
            p["MUTED"]
        )

        self.status.grid(
            row=7,
            column=0,
            sticky="w",
            padx=24,
            pady=(0, 12)
        )

    # ======================================
    # ВЫБОР ПАПКИ И СКАНИРОВАНИЕ
    # ======================================

    def choose_folder(self):

        if self.running:
            return

        path = filedialog.askdirectory(
            title="Select drive or folder",
            parent=self,
            mustexist=True
        )

        if path:

            self.path = os.path.normpath(path)

            self.path_label.configure(
                text=self.path,
                text_color=self.p["TEXT"]
            )

            self.clear_results()

            self.scan_button.configure(
                state="normal"
            )

            self.progress.set(0)

            self.status.configure(
                text="Ready to analyze",
                text_color=self.p["MUTED"]
            )

    def clear_results(self):

        self.result = None

        for item in self.table.get_children():
            self.table.delete(item)

        self.open_button.configure(
            state="disabled"
        )

        self.deep_button.configure(
            state="disabled"
        )

        self.draw_chart()

    # Запуск сканирования
    def start_scan(self):

        if self.running or not self.path:
            return

        if not os.path.isdir(self.path):

            messagebox.showerror(
                "Storage Analyzer",
                "The selected folder is unavailable.",
                parent=self
            )

            return

        self.running = True
        self.cancel = threading.Event()

        self.clear_results()

        self.browse_button.configure(
            state="disabled"
        )

        self.scan_button.configure(
            state="disabled"
        )

        self.stop_button.configure(
            state="normal"
        )

        self.progress.configure(
            mode="indeterminate"
        )

        self.progress.start()

        self.status.configure(
            text="Scanning folders...",
            text_color=self.p["PURPLE"]
        )

        path = self.path
        cancel = self.cancel
        events = self.events

        # Сканируем в отдельном потоке
        def worker():

            try:

                result = scan_folder(
                    path,
                    cancel,
                    lambda data: events.put(
                        ("progress", data)
                    )
                )

                events.put(
                    ("complete", result)
                )

            except Exception as error:

                events.put(
                    ("error", str(error))
                )

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    # Остановка сканирования
    def stop_scan(self):

        self.cancel.set()

        self.stop_button.configure(
            state="disabled"
        )

        self.status.configure(
            text="Stopping scan..."
        )

    # Получение данных из потока
    def poll_events(self):

        self.timer = None

        if self.closing:
            return

        try:

            while True:

                kind, data = (
                    self.events.get_nowait()
                )

                if kind == "progress":

                    if not self.cancel.is_set():

                        self.status.configure(
                            text=(
                                tr('Scanning: {0} files  |  {1}  |  {2} skipped', Formatted(data['files'], ','), format_size(data['size']), data['skipped'])
                            )
                        )

                elif kind == "complete":

                    self.finish_scan()
                    self.result = data
                    self.render_results()

                elif kind == "error":

                    self.finish_scan()

                    self.status.configure(
                        text="Scan failed",
                        text_color="#F87171"
                    )

                    messagebox.showerror(
                        "Storage Analyzer",
                        data,
                        parent=self
                    )

        except queue.Empty:
            pass

        if not self.closing:

            self.timer = self.after(
                150, self.poll_events
            )

    # Восстановление кнопок
    def finish_scan(self):

        self.running = False

        self.progress.stop()

        self.progress.configure(
            mode="determinate"
        )

        self.progress.set(0)

        self.browse_button.configure(
            state="normal"
        )

        self.scan_button.configure(
            state="normal"
        )

        self.stop_button.configure(
            state="disabled"
        )

    # ======================================
    # РЕЗУЛЬТАТЫ СКАНИРОВАНИЯ
    # ======================================

    def render_results(self):

        result = self.result
        total = result["total"]

        for item in self.table.get_children():
            self.table.delete(item)

        for i, row in enumerate(result["rows"]):

            percent = (
                row["size"] / total * 100
                if total else 0
            )

            self.table.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    self.folder_caption(row),
                    format_size(row["size"]),
                    quantity(percent, "%"),
                    count(row["files"])
                ),
                tags=(
                    "odd" if i % 2 else "",
                )
            )

        self.draw_chart()

        if result["rows"]:

            self.open_button.configure(
                state="normal"
            )

            self.deep_button.configure(
                state="normal"
            )

        if result["cancelled"]:

            status = "Scan cancelled - partial results"
            color = "#FBBF24"

        elif result["skipped"]:

            status = "Scan finished with skipped items"
            color = "#FBBF24"

        else:

            status = "Scan completed"
            color = self.p["GREEN"]

        self.status.configure(
            text=(
                tr('{0}  |  {1} files  |  {2} skipped', tr(status), Formatted(result['files'], ','), result['skipped'])
            ),
            text_color=color
        )

        if not result["cancelled"]:
            self.progress.set(1)

    # ======================================
    # КРУГОВАЯ ДИАГРАММА
    # ======================================

    def draw_chart(self):

        self.chart.delete("all")

        for widget in self.legend.winfo_children():
            widget.destroy()

        p = self.p

        self.chart.create_oval(
            8, 8, 144, 144,
            fill=p["BORDER"],
            outline=""
        )

        total = 0
        groups = []

        if self.result:

            total = self.result["total"]

            rows = [
                row for row in self.result["rows"]
                if row["size"] > 0
            ]

            groups = rows[:5]

            remaining = sum(
                row["size"]
                for row in rows[5:]
            )

            if remaining:

                groups.append({
                    "name": "Other",
                    "size": remaining
                })

        metrics = ctk.CTkFrame(self.legend, fg_color="transparent")
        metrics.pack(fill="x", pady=(0, 6))
        metrics.grid_columnconfigure((0, 1), weight=1, uniform="metric")
        files = self.result["files"] if self.result else 0
        for column, (title, value, color) in enumerate((
            ("FILES SCANNED", count(files), p["TEXT"]),
            ("TOTAL SIZE", format_size(total), p["PURPLE"])
        )):
            card = ctk.CTkFrame(metrics, fg_color=p["SIDEBAR"], corner_radius=8)
            card.grid(row=0, column=column, sticky="ew", padx=(0, 4) if column == 0 else (4, 0))
            caption = self.label(card, title, 11, p["MUTED"])
            caption.configure(height=18)
            caption.pack(anchor="w", padx=10, pady=(4, 0))
            self.label(card, value, 20, color, True).pack(anchor="w", padx=10, pady=(0, 4))

        angle = 90

        # Сегменты диаграммы
        if total > 0:

            for i, row in enumerate(groups):

                color = self.colors[
                    i % len(self.colors)
                ]

                extent = (
                    row["size"] / total * 360
                )

                if extent >= 359.999:

                    self.chart.create_oval(
                        8, 8, 144, 144,
                        fill=color,
                        outline=""
                    )

                else:

                    self.chart.create_arc(
                        8, 8, 144, 144,
                        start=angle,
                        extent=-extent,
                        fill=color,
                        outline=p["CARD"],
                        width=2
                    )

                angle -= extent

                # Легенда диаграммы
                legend_row = ctk.CTkFrame(
                    self.legend,
                    fg_color="transparent"
                )

                legend_row.pack(
                    fill="x",
                    pady=1
                )

                ctk.CTkFrame(
                    legend_row,
                    width=12,
                    height=12,
                    corner_radius=4,
                    fg_color=color
                ).pack(
                    side="left",
                    padx=(0, 8)
                )

                name_label = self.label(
                    legend_row,
                    self.folder_caption(row, 35),
                    12
                )
                name_label.configure(height=18)
                name_label.pack(side="left")

                size_label = self.label(
                    legend_row,
                    format_size(row["size"]),
                    12,
                    p["MUTED"],
                    True
                )
                size_label.configure(height=18)
                size_label.pack(side="right")

        else:

            self.label(
                self.legend,
                (
                    "No file data found"
                    if self.result is not None
                    else "Select a folder and start analysis"
                ),
                13,
                p["MUTED"]
            ).pack(
                anchor="w",
                pady=15
            )

        # Центр диаграммы
        self.chart.create_oval(
            26, 26, 126, 126,
            fill=p["CARD"],
            outline=""
        )

        self.chart.create_text(
            76, 69,
            text=format_size(total),
            fill=p["TEXT"],
            font=("Segoe UI", 14, "bold")
        )

        self.chart.create_text(
            76, 90,
            text="Scanned size",
            fill=p["MUTED"],
            font=("Segoe UI", 10)
        )

    def folder_caption(self, row, limit=None):
        name = row["name"]
        if "path" not in row or (row["path"] == self.path and name == "[Files in selected folder]"):
            return tr(name)
        return Literal(name[:limit])

    # ======================================
    # УПРАВЛЕНИЕ ПАПКАМИ
    # ======================================

    def selected_folder(self):

        if not self.result:
            return None

        selection = self.table.selection()

        if not selection:
            return None

        index = int(selection[0])

        return self.result["rows"][index]["path"]

    # Открытие папки в проводнике
    def open_folder(self):

        path = self.selected_folder()

        if not path:
            return

        try:

            os.startfile(path)

        except OSError as error:

            messagebox.showerror(
                "Cannot open folder",
                str(error),
                parent=self
            )

    # Более глубокий анализ
    def analyze_selected(self):

        if self.running:
            return

        path = self.selected_folder()

        if path:

            self.path = path

            self.path_label.configure(
                text=path,
                text_color=self.p["TEXT"]
            )

            self.start_scan()

    # Закрытие анализатора
    def destroy(self):

        if self.closing:
            return

        self.closing = True
        self.cancel.set()

        if self.timer is not None:

            self.after_cancel(self.timer)
            self.timer = None

        self.progress.stop()

        super().destroy()


# ==========================================
# ГЛАВНАЯ СТРАНИЦА STORAGE
# ==========================================

class StoragePage(BaseStoragePage):

    def __init__(self, parent, palette, monitor):

        super().__init__(
            parent,
            palette,
            monitor
        )

        self.analyzer_window = None
        self.large_files_window = None
        self.duplicate_window = None
        self.cleaner_window = None

        # Убираем старую прокручиваемую область
        # для размещения закреплённой панели
        self.scroll.pack_forget()

        self.build_storage_tools()

        # Возвращаем мониторинг накопителей
        # под новую панель инструментов
        self.scroll.pack(
            fill="both",
            expand=True
        )

    # ======================================
    # ЗАКРЕПЛЁННАЯ ПАНЕЛЬ STORAGE TOOLS
    # ======================================

    def build_storage_tools(self):

        p = self.p

        self.tools = self.card(self)

        self.tools.pack(
            fill="x",
            padx=5,
            pady=(0, 12)
        )

        self.tools.grid_columnconfigure(
            0, weight=1
        )

        self.label(
            self.tools,
            "Storage tools",
            20,
            bold=True
        ).grid(
            row=0,
            column=0,
            sticky="w",
            padx=18,
            pady=(14, 2)
        )

        self.label(
            self.tools,
            "Find out what takes up your disk space",
            12,
            p["MUTED"]
        ).grid(
            row=1,
            column=0,
            sticky="w",
            padx=18,
            pady=(0, 6)
        )

        actions = ctk.CTkFrame(self.tools, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 14))
        buttons = (
            ("Open Storage Analyzer", self.open_analyzer, 176),
            ("Large Files Finder", self.open_large_files, 138),
            ("Duplicate Finder", self.open_duplicates, 128),
            ("Smart Cleaner", self.open_cleaner, 112),
        )
        widgets = []
        for text, command, width in buttons:
            button = ctk.CTkButton(
                actions, text=text, width=width, height=38, corner_radius=10,
                fg_color=p["ACTIVE"], hover_color=p["HOVER"], text_color=p["PURPLE"],
                font=("Segoe UI", 13, "bold"), command=command
            )
            button.pack(side="left", padx=(0, 8))
            widgets.append(button)
        self.analyzer_button, self.large_files_button, self.duplicate_button, self.cleaner_button = widgets

    def open_cleaner(self):
        if self.cleaner_window is None or not self.cleaner_window.winfo_exists():
            self.cleaner_window = SmartCleanerWindow(self, self.p)
        self.show_tool_window(self.cleaner_window)

    def open_duplicates(self):
        if self.duplicate_window is None or not self.duplicate_window.winfo_exists():
            self.duplicate_window = DuplicateWindow(self, self.p)
        self.show_tool_window(self.duplicate_window)

    def open_large_files(self):
        if self.large_files_window is None or not self.large_files_window.winfo_exists():
            self.large_files_window = LargeFilesWindow(self, self.p)
        self.show_tool_window(self.large_files_window)

    # Открытие анализатора
    def open_analyzer(self):

        if (
            self.analyzer_window is None
            or not self.analyzer_window.winfo_exists()
        ):

            self.analyzer_window = AnalyzerWindow(
                self,
                self.p
            )

        self.show_tool_window(self.analyzer_window)

    def show_tool_window(self, window):
        window.transient(self.winfo_toplevel())
        window.deiconify()
        window.lift()
        window.focus_force()

    # Закрытие страницы
    def destroy(self):

        if (
            self.analyzer_window is not None
            and self.analyzer_window.winfo_exists()
        ):

            self.analyzer_window.destroy()

        if self.large_files_window is not None and self.large_files_window.winfo_exists():
            self.large_files_window.destroy()

        if self.duplicate_window is not None and self.duplicate_window.winfo_exists():
            self.duplicate_window.destroy()

        if self.cleaner_window is not None and self.cleaner_window.winfo_exists():
            self.cleaner_window.destroy()

        super().destroy()
