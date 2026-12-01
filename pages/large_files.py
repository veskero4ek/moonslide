from core.i18n import Formatted, Literal, count, resolve, tr
from ui.localized import ctk, filedialog, messagebox, tk
import csv
import os
import queue
import threading
from tkinter import font


from core.large_files import CATEGORIES, EXTENSION_CATEGORY, find_large_files, local_drives
from core.storage import format_size
from ui.storage_tools import StorageToolWindow, modified_text, open_file_location


MINIMUMS = {
    "100 MB": 100 * 1024**2,
    "500 MB": 500 * 1024**2,
    "1 GB": 1024**3,
    "5 GB": 5 * 1024**3,
    "10 GB": 10 * 1024**3,
}
PAGE_SIZE = 200
QUICK_SIZES = ("100 MB", "500 MB", "1 GB", "5 GB")
BROWSE = "Browse for a folder..."
REFRESH = "Refresh local drives"
SORT_KEYS = {
    "Name": lambda row: row.name.casefold(),
    "Size": lambda row: row.size,
    "Modified": lambda row: row.modified,
    "Full path": lambda row: row.path.casefold(),
}


class LargeFilesWindow(StorageToolWindow):
    def __init__(self, parent, palette):
        super().__init__(parent, palette)
        self.title("MoonSlide - Large Files Finder")
        self.geometry("700x740")
        self.minsize(540, 580)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self.results = []
        self.page = 0
        self.sort_column = "Size"
        self.descending = True
        self.minimum = "100 MB"
        self.path = ""
        self.selection = None
        self.cancel = threading.Event()
        self.events = queue.SimpleQueue()
        self.timer = None
        self.build_interface()

    def build_interface(self):
        p = self.p
        self.label(
            self, "Large Files Finder", font=("Segoe UI", 18, "bold")
        ).pack(anchor="w", padx=12, pady=(8, 2))
        self.label(self, "Find files taking up your disk space", p["MUTED"]).pack(
            anchor="w", padx=12, pady=(0, 6)
        )

        filters = ctk.CTkFrame(self, fg_color="transparent")
        filters.pack(fill="x", padx=12, pady=(0, 10))
        source = ctk.CTkFrame(filters, fg_color="transparent")
        source.pack(fill="x", pady=(0, 10))
        source.grid_columnconfigure(0, weight=1)
        self.drives = self.menu(source, ["Select a drive"], self.choose_source)
        self.drives.configure(
            height=44,
            fg_color=p["CARD"],
            button_color=p["CARD"],
            button_hover_color=p["CARD"],
            dynamic_resizing=False
        )
        self.drives.grid(row=0, column=0, sticky="ew")
        self.start = self.button(source, "Start scan", self.start_scan, width=84, height=44)
        self.start.configure(text_color=p["PURPLE"])
        self.start.grid(row=0, column=1, padx=(8, 0))
        self.refresh_drives()

        presets = ctk.CTkFrame(filters, fg_color="transparent")
        presets.pack(fill="x")
        self.presets = {}
        for column, value in enumerate(QUICK_SIZES):
            presets.grid_columnconfigure(column, weight=1, uniform="preset")
            button = self.button(
                presets, f"{value}+" if value in MINIMUMS else value,
                lambda choice=value: self.set_minimum(choice), width=72
            )
            button.grid(row=0, column=column, sticky="ew", padx=(0, 7) if column < len(QUICK_SIZES) - 1 else 0)
            self.presets[value] = button

        fields = ctk.CTkFrame(filters, fg_color=p["CARD"])
        self.fields = fields
        for column, title in enumerate(("Minimum size", "Custom (MB)", "File name", "Extension", "Category")):
            self.label(fields, title).grid(row=0, column=column, sticky="w", padx=4)
        fields.grid_columnconfigure(2, weight=1)
        self.minimum_menu = self.menu(fields, [*MINIMUMS, "Custom"], self.set_minimum)
        self.minimum_menu.configure(width=90)
        self.custom = self.entry(fields, "MB")
        self.custom.configure(width=75, state="disabled")
        self.name = self.entry(fields, "Contains...")
        self.extension = self.entry(fields, "e.g. .mp4")
        self.extension.configure(width=70)
        self.category = self.menu(fields, ["All files", *CATEGORIES, "Other files"])
        self.category.configure(width=95)
        for column, widget in enumerate((self.minimum_menu, self.custom, self.name, self.extension, self.category)):
            widget.grid(row=1, column=column, sticky="ew", padx=4, pady=(0, 8))
        sort_menu = self.menu(fields, list(SORT_KEYS), self.sort)
        sort_menu.configure(width=110)
        sort_menu.set("Sort by...")
        sort_menu.grid(row=2, column=0, columnspan=2, sticky="w", padx=4, pady=(0, 8))
        self.set_minimum(self.minimum)

        metrics = ctk.CTkFrame(self, fg_color="transparent")
        metrics.pack(fill="x", padx=12, pady=(0, 10))
        metrics.grid_columnconfigure((0, 1), weight=1, uniform="metric")
        self.matches = self.metric(metrics, 0, "FILES FOUND", p["TEXT"])
        self.total_size = self.metric(metrics, 1, "TOTAL SIZE", p["PURPLE"])
        self.total_size.configure(text="0 B")

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", fill="x")
        table = ctk.CTkFrame(self, fg_color=p["CARD"], corner_radius=12)
        table.pack(fill="both", expand=True, padx=12)
        header = ctk.CTkFrame(table, fg_color="transparent")
        header.pack(fill="x", padx=11, pady=(5, 0))
        self.headings = {}
        for column, side in (("Name", "left"), ("Size", "right")):
            button = self.button(header, "", lambda key=column: self.sort(key), width=0, height=37)
            button.configure(fg_color="transparent", text_color=p["MUTED"])
            button.pack(side=side)
            self.headings[column] = button
        self.list_body = ctk.CTkFrame(table, fg_color="transparent")
        self.list_body.pack(fill="both", expand=True, padx=11, pady=(0, 7))
        self.list_body.grid_columnconfigure(0, weight=1)
        self.list_body.grid_rowconfigure(0, weight=1)
        self.rows = tk.Canvas(
            self.list_body, bg=p["CARD"], height=100, highlightthickness=0, takefocus=True
        )
        self.rows.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = ctk.CTkScrollbar(
            self.list_body, command=self.rows.yview, width=12,
            button_color=p["BORDER"], button_hover_color=p["MUTED"]
        )
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.rows.configure(yscrollcommand=self.scrollbar.set)
        self.rows.bind("<Configure>", lambda event: self.draw_rows())
        self.rows.bind("<Button-1>", self.click_row)
        self.rows.bind("<Double-Button-1>", self.activate_row)
        self.rows.bind("<MouseWheel>", lambda event: self.rows.yview_scroll(
            -int(event.delta / 120) * 2, "units"
        ))
        self.rows.bind("<Up>", lambda event: self.move_selection(-1))
        self.rows.bind("<Down>", lambda event: self.move_selection(1))
        self.rows.bind("<Return>", lambda event: self.open_location())
        self.row_font = font.Font(root=self, family="Segoe UI", size=10, weight="bold")
        self.meta_font = font.Font(root=self, family="Segoe UI", size=9)

        actions = ctk.CTkFrame(footer, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(10, 4))
        self.open_button = self.button(actions, "Open location", self.open_location, width=92, height=32)
        self.export_button = self.button(actions, "Export results", self.export_csv, width=92, height=32)
        self.copy_button = self.button(actions, "Copy path", self.copy_path, width=74, height=32)
        for button in (self.open_button, self.export_button, self.copy_button):
            button.pack(side="left", padx=(0, 7))
        self.open_button.configure(text_color=p["PURPLE"])
        for button in (self.copy_button, self.export_button):
            button.configure(fg_color=p["BUTTON"])
        self.filter_button = self.button(actions, "Filters", self.toggle_filters, width=62, height=32)
        self.filter_button.configure(fg_color=p["BUTTON"])
        self.filter_button.pack(side="right")
        self.pager = ctk.CTkFrame(footer, fg_color="transparent")
        self.previous = self.button(self.pager, "Previous", lambda: self.change_page(-1), width=70)
        self.previous.pack(side="left")
        self.page_label = self.label(self.pager, "")
        self.page_label.pack(side="left", padx=8)
        self.next = self.button(self.pager, "Next", lambda: self.change_page(1), width=55)
        self.next.pack(side="left")

        self.status = self.label(footer, "Ready", p["MUTED"], height=20)
        self.status.pack(anchor="w", padx=12, pady=(0, 5))
        self.location = self.label(footer, "", p["MUTED"], anchor="w", justify="left", wraplength=500)
        self.activity = ctk.CTkProgressBar(
            footer, height=4, mode="indeterminate",
            fg_color=p["BORDER"], progress_color=p["PURPLE"]
        )
        self.activity.set(0)
        self.render_page()

    def refresh_drives(self):
        try:
            drives = local_drives()
        except OSError as error:
            messagebox.showerror("Could not list drives", str(error), parent=self)
            drives = []
        self.drives.configure(values=[*drives, BROWSE, REFRESH])
        self.set_path(self.path or (drives[0] if drives else ""))

    def choose_source(self, value):
        if value == BROWSE:
            self.choose_folder()
        elif value == REFRESH:
            self.refresh_drives()
        else:
            self.set_path(value)

    def set_path(self, path):
        self.path = path
        self.drives.set(f"▱  {path}" if path else "Select a drive or folder")

    def toggle_filters(self):
        if self.fields.winfo_manager():
            self.fields.pack_forget()
        else:
            self.fields.pack(fill="x", pady=(8, 0))

    def choose_folder(self):
        path = filedialog.askdirectory(parent=self, title="Select drive or folder", mustexist=True)
        self.set_path(path or self.path)

    def set_minimum(self, value):
        self.minimum = value
        self.minimum_menu.set(value)
        for choice, button in self.presets.items():
            selected = choice == value
            button.configure(
                fg_color=self.p["ACTIVE"] if selected else self.p["CARD"],
                text_color=self.p["PURPLE"] if selected else self.p["MUTED"]
            )
        self.custom.configure(state="normal" if value == "Custom" else "disabled")
        if value == "Custom":
            self.custom.focus_set()

    def start_scan(self):
        if self.timer is not None:
            return
        root = self.path
        if not root:
            messagebox.showinfo("Select a location", "Choose a drive or folder first.", parent=self)
            return
        minimum = MINIMUMS.get(self.minimum)
        if minimum is None:
            try:
                minimum = int(float(self.custom.get().replace(",", ".")) * 1024**2)
                if minimum <= 0:
                    raise ValueError
            except (ValueError, OverflowError):
                messagebox.showerror("Invalid size", "Enter a positive size in MB.", parent=self)
                return

        filters = (self.name.get().strip(), self.extension.get().strip(), self.category.get())
        self.cancel.clear()
        self.results.clear()
        self.page = 0
        self.render_page()
        self.start.configure(text="Stop scan", command=self.stop_scan)
        self.status.configure(text="Scanning · 0 files checked", text_color=self.p["MUTED"])
        self.matches.configure(text="0")
        self.total_size.configure(text="0 B")
        self.location.configure(text=root)
        self.location.pack(fill="x", padx=12)
        self.activity.pack(fill="x", padx=12, pady=(0, 8))
        self.activity.start()

        def worker():
            try:
                results = find_large_files(
                    root, minimum, *filters, self.cancel,
                    lambda *progress: self.events.put(("progress", progress))
                )
                self.events.put(("done", results))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()
        self.timer = self.after(100, self.poll_scan)
        self.draw_rows()

    def stop_scan(self):
        self.cancel.set()
        self.start.configure(text="Stopping...", state="disabled")

    def poll_scan(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                self.timer = self.after(100, self.poll_scan)
                return
            if kind == "progress":
                checked, matches, size, skipped, location = data
                phase = "Stopping" if self.cancel.is_set() else "Scanning"
                if not location:
                    phase = "Scan stopped" if self.cancel.is_set() else "Scan completed"
                self.status.configure(
                    text=tr('{0} · {1} files checked · {2} entries skipped', tr(phase), Formatted(checked, ','), Formatted(skipped, ',')),
                    text_color=self.p["GREEN"] if phase == "Scan completed" else self.p["MUTED"]
                )
                self.matches.configure(text=count(matches))
                self.total_size.configure(text=format_size(size))
                self.location.configure(text=location)
                continue
            self.timer = None
            self.location.pack_forget()
            self.activity.stop()
            self.activity.set(0)
            self.activity.pack_forget()
            self.start.configure(text="Start scan", command=self.start_scan, state="normal")
            if kind == "done":
                self.results = data
                self.sort_results()
            else:
                self.status.configure(text="Scan failed")
                self.location.configure(text="")
                self.draw_rows()
                messagebox.showerror("Scan failed", data, parent=self)
            return

    def sort(self, column):
        self.descending = not self.descending if column == self.sort_column else column in ("Size", "Modified")
        self.sort_column = column
        self.sort_results()

    def sort_results(self):
        self.results.sort(key=SORT_KEYS[self.sort_column], reverse=self.descending)
        self.page = 0
        self.render_page()

    def change_page(self, delta):
        self.page += delta
        self.render_page()

    def render_page(self):
        self.selection = None
        for column, button in self.headings.items():
            marker = (" ↓" if self.descending else " ↑") if column == self.sort_column else ""
            button.configure(text=tr("{0}{1}", tr("FILE NAME" if column == "Name" else "SIZE"), marker))
        pages = max(1, (len(self.results) + PAGE_SIZE - 1) // PAGE_SIZE)
        if pages > 1:
            self.pager.pack(before=self.status, anchor="w", padx=12, pady=(0, 4))
            self.page_label.configure(text=f"{self.page + 1} / {pages}")
            self.previous.configure(state="normal" if self.page else "disabled")
            self.next.configure(state="normal" if self.page + 1 < pages else "disabled")
        else:
            self.pager.pack_forget()
        self.export_button.configure(state="normal" if self.results else "disabled")
        self.update_selection()
        self.draw_rows()
        self.rows.yview_moveto(0)

    def row_height(self):
        return max(74, self.row_font.metrics("linespace") * 4)

    def draw_rows(self):
        canvas = self.rows
        canvas.delete("all")
        p = self.p
        width = canvas.winfo_width()
        height = self.row_height()
        offset = self.page * PAGE_SIZE
        visible = self.results[offset:offset + PAGE_SIZE]
        canvas.configure(scrollregion=(0, 0, width, max(1, len(visible) * height)),
                         yscrollincrement=max(1, height // 3))
        if not visible:
            text = "Scanning..." if self.timer is not None else "No files to display"
            canvas.create_text(width / 2, 35, text=text, fill=p["MUTED"], font=self.meta_font)
            return
        colors = {"Videos": p["BLUE"], "Archives": "#FBBF24", "Images": p["GREEN"],
                  "Installers": p["GREEN"]}
        for index, row in enumerate(visible, start=offset):
            top = (index - offset) * height
            middle = top + height / 2
            if index == self.selection:
                canvas.create_rectangle(0, top, width, top + height, fill=p["ACTIVE"], outline="")
            canvas.create_line(0, top, width, top, fill=p["BORDER"])
            category = EXTENSION_CATEGORY.get(os.path.splitext(row.name)[1].lower().lstrip("."))
            color = colors.get(category, p["PURPLE"])
            self.draw_file_icon(middle, category, color)
            size = format_size(row.size)
            available = width - self.row_font.measure(resolve(size)) - 36
            canvas.create_text(23, middle - 9, text=Literal(self.fit_text(row.name, self.row_font, available)),
                               anchor="w", fill=p["TEXT"], font=self.row_font)
            folder = Literal(os.path.dirname(row.path))
            if index == self.selection:
                folder = tr('{0}  ·  Modified {1}', folder, modified_text(row))
            canvas.create_text(23, middle + 10, text=Literal(self.fit_text(resolve(folder), self.meta_font, available)),
                               anchor="w", fill=p["MUTED"], font=self.meta_font)
            canvas.create_text(width - 1, middle, text=size, anchor="e", fill=p["TEXT"], font=self.row_font)

    def language_changed(self):
        self.draw_rows()

    def draw_file_icon(self, y, category, color):
        canvas = self.rows
        if category == "Videos":
            canvas.create_rectangle(2, y - 5, 15, y + 6, outline=color)
            canvas.create_polygon(7, y - 2, 7, y + 3, 11, y + 1, fill=color)
        elif category == "Installers":
            canvas.create_oval(2, y - 6, 15, y + 7, outline=color)
            canvas.create_oval(7, y - 1, 10, y + 2, outline=color)
        else:
            canvas.create_polygon(3, y - 7, 10, y - 7, 14, y - 3, 14, y + 7, 3, y + 7,
                                  fill="", outline=color)
            canvas.create_line(10, y - 7, 10, y - 3, 14, y - 3, fill=color)
            if category == "Archives":
                canvas.create_line(7, y - 5, 7, y + 5, fill=color, dash=(1, 2))

    @staticmethod
    def fit_text(text, face, width):
        if width <= 0:
            return ""
        if face.measure(text) <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if face.measure(text[:middle] + "…") <= width:
                low = middle
            else:
                high = middle - 1
        return text[:low] + "…"

    def click_row(self, event):
        start = self.page * PAGE_SIZE
        index = start + int(self.rows.canvasy(event.y) // self.row_height())
        if start <= index < min(len(self.results), start + PAGE_SIZE):
            self.selection = index
            self.rows.focus_set()
            self.update_selection()
            self.draw_rows()
            return True
        return False

    def activate_row(self, event):
        if self.click_row(event):
            self.open_location()

    def move_selection(self, step):
        start = self.page * PAGE_SIZE
        end = min(len(self.results), start + PAGE_SIZE)
        if start < end:
            index = start if self.selection is None else self.selection + step
            self.selection = max(start, min(index, end - 1))
            self.update_selection()
            self.draw_rows()
            top = (self.selection - start) * self.row_height()
            bottom = top + self.row_height()
            if top < self.rows.canvasy(0):
                self.rows.yview_moveto(top / ((end - start) * self.row_height()))
            elif bottom > self.rows.canvasy(self.rows.winfo_height()):
                self.rows.yview_moveto((bottom - self.rows.winfo_height()) / ((end - start) * self.row_height()))
        return "break"

    def update_selection(self):
        state = "normal" if self.selection is not None else "disabled"
        self.open_button.configure(state=state)
        self.copy_button.configure(state=state)

    def selected_file(self):
        return self.results[self.selection] if self.selection is not None else None

    def open_location(self):
        row = self.selected_file()
        if row:
            open_file_location(self, row.path)

    def copy_path(self):
        row = self.selected_file()
        if row:
            self.clipboard_clear()
            self.clipboard_append(row.path)

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="Export scan results", initialfile="large-files.csv",
            defaultextension=".csv", filetypes=[("CSV file", "*.csv")]
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(("Full path", "Size (bytes)", "Modified (local time)"))
                writer.writerows((row.path, row.size, modified_text(row)) for row in self.results)
        except OSError as error:
            messagebox.showerror("Could not export results", str(error), parent=self)

    def destroy(self):
        self.cancel.set()
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        self.activity.stop()
        super().destroy()
