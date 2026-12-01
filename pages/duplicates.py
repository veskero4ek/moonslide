from core.i18n import Formatted, count, tr
from ui.localized import ctk, filedialog, messagebox, tk
import os
import queue
import threading
from contextlib import closing


from core.duplicates import GROUP_ORDERS, find_duplicates, path_key
from core.large_files import CATEGORIES, local_drives
from core.storage import format_size
from ui.storage_tools import StorageToolWindow, modified_text, open_file_location


GROUP_PAGE = 6
FILE_PAGE = 12
MINIMUMS = {"Any size": 0, "1 MiB": 1024**2, "10 MiB": 10 * 1024**2,
            "100 MiB": 100 * 1024**2, "1 GiB": 1024**3}


class DuplicateWindow(StorageToolWindow):
    def __init__(self, parent, palette):
        super().__init__(parent, palette)
        self.title("MoonSlide - Duplicate Finder")
        self.geometry("720x760")
        self.minsize(580, 640)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.results = None
        self.summary = (0, 0, 0, 0, 0)
        self.incomplete = False
        self.groups = []
        self.members = []
        self.group_page = self.file_page = 0
        self.expanded = self.selected = None
        self.cancel = threading.Event()
        self.events = queue.SimpleQueue()
        self.delivery_lock = threading.Lock()
        self.closed = threading.Event()
        self.job = self.timer = self.search_timer = None
        self.refresh_pending = False
        self.state_text = "Choose locations to scan"
        self.build_interface()

    def build_interface(self):
        p = self.p
        self.label(self, "Duplicate Finder", font=("Segoe UI", 18, "bold")).pack(
            anchor="w", padx=14, pady=(8, 0)
        )
        self.label(self, "Find identical files across your drives and folders", p["MUTED"]).pack(
            anchor="w", padx=14, pady=(0, 6)
        )
        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", padx=14, pady=(0, 8))
        self.locations = self.button(toolbar, "Locations (0)", self.toggle_locations, width=106)
        self.locations.pack(side="left", padx=(0, 6))
        self.minimum = self.menu(toolbar, list(MINIMUMS))
        self.minimum.configure(width=90)
        self.minimum.pack(side="left", padx=(0, 6))
        self.category = self.menu(toolbar, ["All files", *CATEGORIES, "Other files"])
        self.category.configure(width=105)
        self.category.pack(side="left")
        self.scan_button = self.button(toolbar, "Start scan", self.start_scan, width=90)
        self.scan_button.configure(text_color=p["PURPLE"])
        self.scan_button.pack(side="right")
        self.location_panel = ctk.CTkFrame(self, fg_color=p["CARD"], corner_radius=10)
        self.build_locations()

        metrics = ctk.CTkFrame(self, fg_color="transparent")
        metrics.pack(fill="x", padx=14, pady=(0, 8))
        metrics.grid_columnconfigure((0, 1), weight=1, uniform="metric")
        self.copies_value = self.metric(metrics, 0, "DUPLICATE FILES", p["TEXT"])
        self.space_value = self.metric(metrics, 1, "RECOVERABLE SPACE", p["GREEN"])
        self.groups_value = self.metric(metrics, 0, "DUPLICATE GROUPS", p["PURPLE"], row=1)
        self.checked_value = self.metric(metrics, 1, "FILES SCANNED", p["BLUE"], row=1)
        self.space_value.configure(text="0 B")

        searchbar = ctk.CTkFrame(self, fg_color="transparent")
        searchbar.pack(fill="x", padx=14, pady=(0, 8))
        self.search = self.entry(searchbar, "Search file paths...")
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 7))
        self.search.bind("<KeyRelease>", self.search_changed)
        self.order = self.menu(searchbar, list(GROUP_ORDERS), lambda _: self.reset_results_view())
        self.order.configure(width=150)
        self.order.pack(side="right")

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=14, pady=(7, 6))
        actions = ctk.CTkFrame(footer, fg_color="transparent")
        actions.pack(fill="x")
        self.open_button = self.button(actions, "Open location", self.open_location, width=92)
        self.open_button.configure(text_color=p["PURPLE"])
        self.copy_button = self.button(actions, "Copy path", self.copy_path, width=73)
        self.export_button = self.button(actions, "Export results", self.export, width=95)
        for button in (self.open_button, self.export_button, self.copy_button):
            button.pack(side="left", padx=(0, 6))
        for button in (self.copy_button, self.export_button):
            button.configure(fg_color=p["BUTTON"])
        self.page_row = ctk.CTkFrame(actions, fg_color="transparent")
        self.previous = self.button(self.page_row, "‹", lambda: self.change_group_page(-1), width=30)
        self.previous.pack(side="left")
        self.page_label = self.label(self.page_row, "", p["MUTED"])
        self.page_label.pack(side="left", padx=6)
        self.next = self.button(self.page_row, "›", lambda: self.change_group_page(1), width=30)
        self.next.pack(side="left")
        self.status = self.label(footer, self.state_text, p["MUTED"], height=23, anchor="w")
        self.status.pack(fill="x")
        self.detail = self.entry(footer, "")
        self.detail.configure(state="readonly")
        self.cards = ctk.CTkScrollableFrame(
            self, height=70, fg_color="transparent", scrollbar_button_color=p["BORDER"],
            scrollbar_button_hover_color=p["MUTED"]
        )
        self.cards.pack(fill="both", expand=True, padx=(14, 8))
        self.render_cards()

    def build_locations(self):
        p = self.p
        panel = self.location_panel
        toolbar = ctk.CTkFrame(panel, fg_color="transparent")
        toolbar.pack(fill="x", padx=8, pady=(7, 3))
        self.drives = self.menu(toolbar, ["Add a local drive"], self.add_drive)
        self.drives.configure(width=112)
        self.drives.pack(side="left", padx=(0, 6))
        self.button(toolbar, "Add folder", lambda: self.choose_folder(False), width=84).pack(side="left", padx=(0, 6))
        self.button(toolbar, "Exclude folder", lambda: self.choose_folder(True), width=98).pack(side="left")
        self.sources = []
        self.exclusions = []
        lists = ctk.CTkFrame(panel, fg_color="transparent")
        lists.pack(fill="x", padx=8, pady=(0, 7))
        lists.grid_columnconfigure((0, 1), weight=1, uniform="list")
        self.location_lists = []
        for column, title, paths in ((0, "Scan locations", self.sources), (1, "Excluded folders", self.exclusions)):
            box = ctk.CTkFrame(lists, fg_color="transparent")
            box.grid(row=0, column=column, sticky="ew", padx=3)
            self.label(box, title, p["MUTED"], height=20).pack(anchor="w")
            rows = tk.Listbox(box, height=2, width=14, highlightthickness=0, borderwidth=0,
                              exportselection=False, background=p["BG"], foreground=p["TEXT"],
                              selectbackground=p["ACTIVE"], selectforeground=p["TEXT"])
            rows.pack(fill="x")
            self.location_lists.append(rows)
            self.button(box, "Remove selected", lambda w=rows, data=paths: self.remove_path(w, data),
                        width=105, height=24).pack(anchor="w", pady=(3, 0))

    def toggle_locations(self):
        if self.location_panel.winfo_manager():
            self.location_panel.pack_forget()
            return
        try:
            drives = local_drives()
        except OSError:
            drives = []
        self.drives.configure(values=drives or ["No local drives"], state="normal" if drives else "disabled")
        self.drives.set("Add a local drive")
        self.location_panel.pack(fill="x", padx=14, pady=(0, 8), after=self.locations.master)

    def add_drive(self, drive):
        self.add_path(drive, False)
        self.drives.set("Add a local drive")

    def choose_folder(self, exclude):
        path = filedialog.askdirectory(
            parent=self, mustexist=True, title="Exclude a folder" if exclude else "Add a folder"
        )
        if path:
            self.add_path(path, exclude)

    def add_path(self, path, exclude):
        paths = self.exclusions if exclude else self.sources
        if path_key(path) not in map(path_key, paths):
            normalized = os.path.abspath(path)
            paths.append(normalized)
            self.location_lists[int(exclude)].insert("end", normalized)
        self.locations.configure(text=tr('Locations ({0})', len(self.sources)))

    def remove_path(self, rows, paths):
        selected = rows.curselection()
        if selected:
            del paths[selected[0]]
            rows.delete(selected[0])
        self.locations.configure(text=tr('Locations ({0})', len(self.sources)))

    def update_metrics(self):
        checked, _, groups, copies, savings = self.summary
        self.checked_value.configure(text=count(checked))
        self.groups_value.configure(text=count(groups))
        self.copies_value.configure(text=count(copies))
        self.space_value.configure(text=format_size(savings))

    def start_scan(self):
        if self.job:
            return
        if not self.sources:
            if not self.location_panel.winfo_manager():
                self.toggle_locations()
            self.status.configure(text="Add at least one drive or folder")
            return
        self.location_panel.pack_forget()
        if self.results:
            self.results.close()
            self.results = None
        self.summary = (0, 0, 0, 0, 0)
        self.update_metrics()
        self.groups = []
        self.members = []
        self.group_page = self.file_page = 0
        self.expanded = None
        self.set_selected(None)
        self.state_text = "Listing files"
        self.status.configure(text=self.state_text, text_color=self.p["MUTED"])
        self.scan_button.configure(text="Stop scan", command=self.stop_scan)
        self.cancel.clear()
        roots, excluded = tuple(self.sources), tuple(self.exclusions)
        minimum, category = MINIMUMS[self.minimum.get()], self.category.get()
        cancel, events = self.cancel, self.events
        self.submit("scan", lambda: find_duplicates(
            roots, excluded, minimum, category, cancel,
            lambda *event: events.put(("progress", event))
        ))
        self.render_cards()

    def stop_scan(self):
        self.cancel.set()
        self.scan_button.configure(text="Stopping...", state="disabled")
        self.status.configure(text="Stopping scan...")

    def submit(self, kind, work):
        self.job = kind
        self.export_button.configure(state="disabled")
        if kind != "scan":
            self.scan_button.configure(state="disabled")

        lock, closed, events = self.delivery_lock, self.closed, self.events
        resource = self.results

        def worker():
            try:
                data = work()
            except Exception as error:
                with lock:
                    if closed.is_set():
                        if resource:
                            resource.close()
                    else:
                        events.put(("error", str(error)))
                return
            with lock:
                if closed.is_set():
                    if kind == "scan":
                        data[0].close()
                    elif resource:
                        resource.close()
                else:
                    events.put((kind, data))

        threading.Thread(target=worker, daemon=kind != "scan", name=f"Duplicate Finder {kind}").start()
        self.timer = self.after(80, self.poll)

    def poll(self):
        self.timer = None
        while True:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                self.timer = self.after(80, self.poll)
                return
            if kind == "progress":
                phase, checked, skipped, _ = data
                if not self.cancel.is_set():
                    self.status.configure(text=tr('{0} · {1} files checked · {2} skipped', tr(phase), Formatted(checked, ','), Formatted(skipped, ',')))
                self.checked_value.configure(text=count(checked))
                continue
            self.finish_job(kind, data)
            return

    def finish_job(self, kind, data):
        job = self.job
        self.job = None
        self.scan_button.configure(text="Start scan", command=self.start_scan, state="normal")
        if kind == "scan":
            self.results, self.summary, self.incomplete = data
            self.incomplete = self.incomplete or self.cancel.is_set()
            self.update_metrics()
            checked, skipped, _, _, _ = self.summary
            phase = "Scan stopped · incomplete results" if self.incomplete else "Scan completed"
            self.state_text = tr('{0} · {1} checked · {2} skipped', tr(phase), Formatted(checked, ','), Formatted(skipped, ','))
            color = "#FBBF24" if self.incomplete else self.p["GREEN"]
            self.status.configure(text=self.state_text, text_color=color)
            self.load_page()
        elif kind == "page":
            if not self.refresh_pending:
                self.groups, self.members, self.has_next, self.more_members = data
                self.render_cards()
        elif kind == "export":
            self.status.configure(text=tr('{0} · CSV exported', self.state_text))
        else:
            if job == "scan":
                self.state_text = "Scan failed"
                self.status.configure(text=self.state_text, text_color=self.p["MUTED"])
                self.render_cards()
            elif job == "export":
                self.status.configure(text=self.state_text)
            messagebox.showerror("Duplicate Finder", data, parent=self)
        if self.refresh_pending and not self.job:
            self.load_page()
        self.export_button.configure(state="normal" if self.results and self.summary[2] and not self.job else "disabled")

    def search_changed(self, event):
        if self.search_timer is not None:
            self.after_cancel(self.search_timer)
        self.search_timer = self.after(220, self.apply_search)

    def apply_search(self):
        self.search_timer = None
        self.reset_results_view()

    def reset_results_view(self):
        self.group_page = self.file_page = 0
        self.expanded = None
        self.load_page()

    def change_group_page(self, delta):
        self.group_page += delta
        self.expanded = None
        self.file_page = 0
        self.load_page()

    def toggle_group(self, group_id):
        self.expanded = None if group_id == self.expanded else group_id
        self.file_page = 0
        self.load_page()

    def change_file_page(self, delta):
        if self.job:
            return
        self.file_page += delta
        self.load_page()

    def load_page(self):
        if not self.results:
            return
        if self.job:
            self.refresh_pending = True
            return
        self.refresh_pending = False
        self.set_selected(None)
        for button in (self.previous, self.next):
            button.configure(state="disabled")
        results, group_id = self.results, self.expanded
        search, order = self.search.get().strip(), self.order.get()
        group_offset, file_offset = self.group_page * GROUP_PAGE, self.file_page * FILE_PAGE

        def fetch():
            with closing(results.connect()) as db:
                groups = results.group_page(db, search, order, group_offset, GROUP_PAGE + 1)
                members = results.members(db, group_id, file_offset, FILE_PAGE + 1) if group_id else []
            return groups[:GROUP_PAGE], members[:FILE_PAGE], len(groups) > GROUP_PAGE, len(members) > FILE_PAGE

        self.submit("page", fetch)

    def render_cards(self):
        for child in self.cards.winfo_children():
            child.destroy()
        self.page_row.pack_forget()
        if not self.groups:
            if self.job == "scan":
                text = "Scanning selected locations..."
            elif self.results and self.summary[2]:
                text = "No groups match your search"
            elif self.results:
                text = "No duplicate groups found"
            else:
                text = "Add drives or folders to look for duplicate files"
            self.label(self.cards, text, self.p["MUTED"]).pack(pady=14)
            self.set_selected(None)
            self.export_button.configure(state="disabled")
            return

        p = self.p
        for group_id, name, copies, size, savings in self.groups:
            card = ctk.CTkFrame(self.cards, fg_color=p["CARD"], corner_radius=12)
            card.pack(fill="x", pady=(0, 8))
            expanded = group_id == self.expanded
            header = ctk.CTkFrame(card, fg_color="transparent")
            header.pack(fill="x", padx=8, pady=(5, 0))
            count = self.label(header, tr('{0} copies', Formatted(copies, ',')), "#FBBF24")
            count.pack(side="right", padx=(6, 3))
            marker = "⌄" if expanded else "›"
            button = self.button(header, f"{marker}  {self.short_text(name, 37)}",
                                 lambda key=group_id: self.toggle_group(key), anchor="w", width=0,
                                 font=("Segoe UI", 13, "bold"))
            button.configure(fg_color="transparent")
            button.pack(side="left", fill="x", expand=True)
            self.label(card, tr('Potential savings: {0}', format_size(savings)), p["MUTED"], height=23).pack(
                anchor="w", padx=11, pady=(0, 5)
            )
            if expanded:
                self.render_members(card)
        if self.group_page or self.has_next:
            self.page_row.pack(side="right")
            self.page_label.configure(text=tr('Page {0}', self.group_page + 1))
            self.previous.configure(state="normal" if self.group_page else "disabled")
            self.next.configure(state="normal" if self.has_next else "disabled")

    @staticmethod
    def short_text(text, limit):
        if len(text) <= limit:
            return text
        left = (limit - 1) // 2
        return text[:left] + "…" + text[-(limit - left - 1):]

    def render_members(self, card):
        for row in self.members:
            extension = f".{row.extension}" if row.extension else tr("No extension")
            text = tr("{0}\n{1} · {2} · {3}", self.short_text(row.path, 56),
                      format_size(row.size), extension, modified_text(row))
            button = self.button(card, text, lambda item=row: self.set_selected(item),
                                 anchor="w", width=0, height=44, font=("Segoe UI", 12))
            button.configure(fg_color=self.p["BG"])
            button.pack(fill="x", padx=10, pady=(0, 6))
        if self.file_page or self.more_members:
            footer = ctk.CTkFrame(card, fg_color="transparent")
            footer.pack(fill="x", padx=10, pady=(0, 7))
            prev = self.button(footer, "Previous copies", lambda: self.change_file_page(-1), width=94)
            prev.configure(state="normal" if self.file_page else "disabled")
            prev.pack(side="left")
            more = self.button(footer, "More copies", lambda: self.change_file_page(1), width=94)
            more.configure(state="normal" if self.more_members else "disabled")
            more.pack(side="right")

    def set_selected(self, row):
        self.selected = row
        state = "normal" if row else "disabled"
        self.open_button.configure(state=state)
        self.copy_button.configure(state=state)
        if row:
            self.detail.configure(state="normal")
            self.detail.delete(0, "end")
            self.detail.insert(0, row.path)
            self.detail.configure(state="readonly")
            self.detail.pack(fill="x", pady=(3, 0))
        else:
            self.detail.pack_forget()

    def copy_path(self):
        if self.selected:
            self.clipboard_clear()
            self.clipboard_append(self.selected.path)

    def open_location(self):
        if self.selected:
            open_file_location(self, self.selected.path)

    def export(self):
        if not self.results or self.job:
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="Export duplicate groups to a new file", initialfile="duplicates.csv",
            defaultextension=".csv", filetypes=[("CSV file", "*.csv")]
        )
        if path:
            results, incomplete = self.results, self.incomplete
            self.cancel.clear()
            cancel = self.cancel
            self.status.configure(text=tr('{0} · Exporting CSV', self.state_text))
            self.submit("export", lambda: results.export(path, incomplete, cancel))

    def destroy(self):
        self.cancel.set()
        if self.timer is not None:
            self.after_cancel(self.timer)
        if self.search_timer is not None:
            self.after_cancel(self.search_timer)
        with self.delivery_lock:
            self.closed.set()
            finished = False
            while not self.events.empty():
                kind, data = self.events.get_nowait()
                finished |= kind != "progress"
                if kind == "scan":
                    data[0].close()
            if self.results and (not self.job or finished):
                self.results.close()
            # An active query or export releases its index after closing its connection.
            self.results = None
        super().destroy()
