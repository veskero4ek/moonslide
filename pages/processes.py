from core.i18n import Formatted, quantity, tr
from ui.localized import ctk, messagebox, tk, ttk
class ProcessesPage(ctk.CTkFrame):

    def __init__(self, parent, palette, monitor):
        super().__init__(
            parent,
            fg_color="transparent"
        )

        self.p = palette
        self.monitor = monitor

        self.rows = []
        self.version = -1

        self.sort_column = "cpu"
        self.descending = True

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # Заголовок
        self.label(
            self,
            "Processes",
            30,
            bold=True
        ).grid(
            row=0, column=0,
            sticky="w"
        )

        self.label(
            self,
            "Monitor and manage running applications",
            13,
            palette["MUTED"]
        ).grid(
            row=1, column=0,
            sticky="w",
            pady=(0, 20)
        )

        # Верхняя панель
        toolbar = ctk.CTkFrame(
            self,
            fg_color=palette["CARD"],
            corner_radius=14
        )

        toolbar.grid(
            row=2, column=0,
            sticky="ew",
            pady=(0, 12)
        )

        toolbar.grid_columnconfigure(0, weight=1)

        self.search_var = tk.StringVar()

        self.search_var.trace_add(
            "write",
            lambda *args: self.refresh_table()
        )

        self.search = ctk.CTkEntry(
            toolbar,
            textvariable=self.search_var,
            placeholder_text="Search by name or PID...",
            height=42,
            corner_radius=9,
            fg_color=palette["BG"],
            border_color=palette["BORDER"],
            text_color=palette["TEXT"]
        )

        self.search.grid(
            row=0, column=0,
            sticky="ew",
            padx=14,
            pady=14
        )

        self.count_label = self.label(
            toolbar,
            "0 processes",
            12,
            palette["MUTED"]
        )

        self.count_label.grid(
            row=0, column=1,
            padx=(0, 16)
        )

        # Контейнер таблицы
        container = ctk.CTkFrame(
            self,
            fg_color=palette["CARD"],
            corner_radius=14,
            border_width=1,
            border_color=palette["BORDER"]
        )

        container.grid(
            row=3, column=0,
            sticky="nsew"
        )

        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(0, weight=1)

        # Оформление таблицы
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure(
            "MoonSlide.Treeview",
            background=palette["CARD"],
            fieldbackground=palette["CARD"],
            foreground=palette["TEXT"],
            borderwidth=0,
            rowheight=36,
            font=("Segoe UI", 11)
        )

        style.configure(
            "MoonSlide.Treeview.Heading",
            background=palette["SIDEBAR"],
            foreground=palette["MUTED"],
            relief="flat",
            padding=10,
            font=("Segoe UI", 11, "bold")
        )

        style.map(
            "MoonSlide.Treeview",
            background=[
                ("selected", palette["ACTIVE"])
            ],
            foreground=[
                ("selected", palette["TEXT"])
            ]
        )

        style.map(
            "MoonSlide.Treeview.Heading",
            background=[
                ("active", palette["HOVER"])
            ]
        )

        # Таблица процессов
        self.table = ttk.Treeview(
            container,
            columns=("name", "pid", "cpu", "ram"),
            show="headings",
            selectmode="browse",
            style="MoonSlide.Treeview"
        )

        self.table.grid(
            row=0, column=0,
            sticky="nsew",
            padx=(10, 0),
            pady=10
        )

        columns = [
            ("name", "Process name", 250, "w"),
            ("pid", "PID", 80, "center"),
            ("cpu", "CPU", 100, "e"),
            ("ram", "Memory", 120, "e")
        ]

        self.headings = {}

        for key, title, width, anchor in columns:

            self.headings[key] = title

            self.table.heading(
                key,
                text=title,
                command=lambda k=key: self.sort_by(k)
            )

            self.table.column(
                key,
                width=width,
                minwidth=65,
                anchor=anchor,
                stretch=(key == "name")
            )

        # Полосатые строки
        self.table.tag_configure(
            "even",
            background=palette["CARD"]
        )

        self.table.tag_configure(
            "odd",
            background=palette["SIDEBAR"]
        )

        # Прокрутка
        scrollbar = ctk.CTkScrollbar(
            container,
            command=self.table.yview,
            button_color=palette["BORDER"],
            button_hover_color=palette["MUTED"]
        )

        scrollbar.grid(
            row=0, column=1,
            sticky="ns",
            padx=(0, 6),
            pady=10
        )

        self.table.configure(
            yscrollcommand=scrollbar.set
        )

        self.table.bind(
            "<<TreeviewSelect>>",
            self.selection_changed
        )

        # Нижняя панель
        footer = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        footer.grid(
            row=4, column=0,
            sticky="ew",
            pady=14
        )

        self.selected_label = self.label(
            footer,
            "No process selected",
            12,
            palette["MUTED"]
        )

        self.selected_label.pack(side="left")

        self.end_button = ctk.CTkButton(
            footer,
            text="End process",
            width=135,
            height=38,
            corner_radius=9,
            fg_color="#492832",
            hover_color="#693440",
            text_color="#F87171",
            font=("Segoe UI", 13, "bold"),
            command=self.end_process,
            state="disabled"
        )

        self.end_button.pack(side="right")

        self.update_headings()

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

    # Сортировка по столбцам
    def sort_by(self, column):

        if self.sort_column == column:
            self.descending = not self.descending

        else:
            self.sort_column = column
            self.descending = column in ("cpu", "ram")

        self.update_headings()
        self.refresh_table()

    def update_headings(self):

        for key, title in self.headings.items():

            if key == self.sort_column:
                arrow = " ↓" if self.descending else " ↑"
            else:
                arrow = ""

            self.table.heading(
                key,
                text=tr("{0}{1}", tr(title), arrow)
            )

    # Поиск выбранного процесса
    def get_selected(self):

        selection = self.table.selection()

        if not selection:
            return None

        pid = int(selection[0])

        return next(
            (
                row for row in self.rows
                if row["pid"] == pid
            ),
            None
        )

    # Обновление таблицы
    def refresh_table(self, selected=None):

        if selected is None:
            selected = self.get_selected()

        position = self.table.yview()

        query = self.search_var.get().strip().lower()

        rows = [
            row for row in self.rows
            if query in row["name"].lower()
            or query in str(row["pid"])
        ]

        def sort_value(row):

            value = row[self.sort_column]

            if isinstance(value, str):
                return value.lower()

            return value if value is not None else -1

        rows.sort(
            key=sort_value,
            reverse=self.descending
        )

        children = self.table.get_children()

        if children:
            self.table.delete(*children)

        selected_id = None

        for index, row in enumerate(rows):

            cpu = (
                quantity(row["cpu"], "%")
                if row["cpu"] is not None else tr("N/A")
            )

            ram = (
                tr('{0} MiB', Formatted(row['ram'], '.1f'))
                if row["ram"] is not None else tr("N/A")
            )

            self.table.insert(
                "",
                "end",
                iid=str(row["pid"]),
                values=(
                    row["name"],
                    row["pid"],
                    cpu,
                    ram
                ),
                tags=(
                    "even" if index % 2 == 0 else "odd",
                )
            )

            if selected and (
                row["pid"] == selected["pid"]
                and row["created"] == selected["created"]
            ):
                selected_id = str(row["pid"])

        # Сохраняем положение прокрутки
        if position:
            self.table.yview_moveto(position[0])

        # Сохраняем выбранный процесс
        if selected_id is not None:
            self.table.selection_set(selected_id)

        self.count_label.configure(
            text=tr('{0} / {1} processes', len(rows), len(self.rows))
        )

        self.selection_changed()

    # Получение новых данных
    def render(self):

        version, rows = self.monitor.snapshot

        if version == self.version:
            return

        selected = self.get_selected()

        self.version = version
        self.rows = rows

        self.refresh_table(selected)

    # Выбор процесса
    def selection_changed(self, event=None):

        row = self.get_selected()

        if row is None:
            self.selected_label.configure(
                text="No process selected"
            )

            self.end_button.configure(
                state="disabled"
            )

            return

        self.selected_label.configure(
            text=tr('{0}  |  PID: {1}', row['name'], row['pid'])
        )

        self.end_button.configure(state="normal")

    # Завершение процесса
    def end_process(self):

        row = self.get_selected()

        if row is None:
            return

        confirmed = messagebox.askyesno(
            "End process",
            tr('End {0}?\n\nPID: {1}\n\nUnsaved data may be lost.', row['name'], row['pid']),
            icon="warning",
            parent=self.winfo_toplevel()
        )

        if not confirmed:
            return

        try:
            self.monitor.terminate(row)

            self.selected_label.configure(
                text="Termination requested"
            )

            self.monitor.request()

        except Exception as error:
            messagebox.showerror(
                "Cannot end process",
                str(error),
                parent=self.winfo_toplevel()
            )
