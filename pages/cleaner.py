from core.i18n import Formatted, resolve, tr
from ui.localized import ctk, messagebox, tk, ttk
import queue
import subprocess
import threading


from core.cleaner import CATEGORIES, clean_files, clean_recycle_bin, scan_files, windows_rules
from core.storage import format_size
from core.windows_cleanup import query_bin
from ui.storage_tools import StorageToolWindow


PAGE_SIZE = 80


def confirm_cleanup(parent, files, permanent):
    if not files:
        return False
    shader_warning = ""
    if any(item.category == "shaders" for item in files):
        shader_warning = "\n\nGames may temporarily stutter while the shader cache rebuilds."
    size = format_size(sum(item.size for item in files))
    operation = "Permanently delete" if permanent else "Move to the Recycle Bin"
    if not messagebox.askyesno(
        "Confirm cleanup", tr('{0}: {1} selected files ({2})?{3}', tr(operation), Formatted(len(files), ','), size, tr(shader_warning)),
        parent=parent, default="no"
    ):
        return False
    return not permanent or messagebox.askyesno(
        "Permanent deletion",
        "These files will bypass the Recycle Bin and cannot be restored using MoonSlide. Continue?",
        parent=parent, default="no", icon="warning"
    )


def confirm_empty_bin(parent, info):
    return bool(info and info[0]) and messagebox.askyesno(
        "Empty Recycle Bin permanently",
        tr('Permanently remove {0} items ({1}) from the Windows Recycle Bin on all drives?', Formatted(info[0], ','), format_size(info[1])),
        parent=parent, default="no", icon="warning"
    )


class SmartCleanerWindow(StorageToolWindow):
    def __init__(self, parent, palette):
        super().__init__(parent, palette)
        self.title("MoonSlide - Smart Cleaner")
        self.geometry("760x800")
        self.minsize(630, 640)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.events = queue.SimpleQueue()
        self.cancel = threading.Event()
        self.job = self.timer = None
        self.scan_result = self.bin_info = self.report = None
        self.bin_reviewed = False
        self.selected = set()
        self.grouped = {}
        self.page = 0
        self.view = "overview"
        self.build_interface()

    def build_interface(self):
        p = self.p
        self.label(self, "Smart Cleaner", font=("Segoe UI", 19, "bold")).pack(
            anchor="w", padx=14, pady=(9, 0)
        )
        self.label(self, "Review temporary files before cleanup", p["MUTED"]).pack(
            anchor="w", padx=14, pady=(0, 7)
        )
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=14, pady=(6, 8))
        actions = ctk.CTkFrame(footer, fg_color="transparent")
        actions.pack(fill="x")
        self.scan_button = self.button(actions, "Scan system", self.start_scan, width=106, height=34)
        self.scan_button.configure(fg_color=p["BUTTON"])
        self.scan_button.pack(side="left", padx=(0, 7))
        self.review_button = self.button(actions, "Review cleanup", self.open_review, width=112, height=34)
        self.review_button.configure(text_color=p["PURPLE"])
        self.review_button.pack(side="left", padx=(0, 7))
        self.report_button = self.button(actions, "Last report", self.show_report, width=86)
        self.stop_button = self.button(actions, "Cancel operation", self.stop, width=116)
        self.stop_button.pack(side="right")
        self.status = self.label(footer, "Ready to scan", p["MUTED"], height=23, anchor="w")
        self.status.pack(fill="x")

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=14)
        self.overview = ctk.CTkFrame(self.content, fg_color="transparent")
        self.review = ctk.CTkFrame(self.content, fg_color="transparent")
        self.build_overview()
        self.build_review()
        self.show_view("overview")

    def build_overview(self):
        p = self.p
        summary = ctk.CTkFrame(self.overview, fg_color=p["CARD"], corner_radius=12)
        summary.pack(fill="x", pady=(0, 9))
        self.label(summary, "SELECTED FOR CLEANUP", p["MUTED"], height=22).pack(
            anchor="w", padx=13, pady=(8, 0)
        )
        self.selected_size = self.label(summary, "0 B", p["GREEN"], font=("Segoe UI", 34, "bold"))
        self.selected_size.pack(anchor="w", padx=13)
        self.selected_count = self.label(summary, "0 files selected", p["MUTED"], height=22)
        self.selected_count.pack(anchor="w", padx=13)
        self.selection_share = ctk.CTkProgressBar(
            summary, height=5, fg_color=p["BORDER"], progress_color=p["GREEN"]
        )
        self.selection_share.pack(fill="x", padx=13, pady=(3, 10))
        self.selection_share.set(0)
        categories = ctk.CTkFrame(self.overview, fg_color=p["CARD"], corner_radius=12)
        categories.pack(fill="both", expand=True)
        self.label(categories, "CLEANUP CATEGORIES", p["MUTED"], height=22).pack(
            anchor="w", padx=11, pady=(8, 0)
        )
        rows = ctk.CTkScrollableFrame(
            categories, fg_color="transparent", height=70,
            scrollbar_button_color=p["BORDER"], scrollbar_button_hover_color=p["MUTED"]
        )
        rows.pack(fill="both", expand=True, padx=(10, 4), pady=(0, 5))
        self.category_widgets = {}
        for key, (title, hint) in CATEGORIES.items():
            row = self.category_row(rows)
            check = ctk.CTkCheckBox(
                row, text=title, command=lambda category=key: self.toggle_category(category),
                checkbox_width=17, checkbox_height=17, border_width=1, corner_radius=5,
                fg_color=p["ACTIVE"], border_color=p["MUTED"], hover_color=p["HOVER"],
                checkmark_color=p["PURPLE"], text_color=p["TEXT"]
            )
            check.grid(row=0, column=0, sticky="w")
            self.label(row, hint, p["MUTED"], height=18, font=("Segoe UI", 11)).grid(
                row=1, column=0, sticky="w", padx=(23, 0)
            )
            size = self.label(row, "—", font=("Segoe UI", 13, "bold"))
            size.grid(row=0, column=1, rowspan=2, sticky="e")
            self.category_widgets[key] = (check, size)
        row = self.category_row(rows)
        self.label(row, "Recycle Bin", font=("Segoe UI", 13, "bold"), height=19).grid(
            row=0, column=0, sticky="w"
        )
        self.bin_size = self.label(row, "—", p["MUTED"], height=19)
        self.bin_size.grid(row=1, column=0, sticky="w")
        actions = ctk.CTkFrame(row, fg_color="transparent")
        actions.grid(row=0, column=1, rowspan=2, sticky="e")
        self.bin_open = self.button(actions, "Open bin", self.review_bin, width=76)
        self.bin_open.pack(side="left", padx=(0, 6))
        self.bin_empty = self.button(actions, "Empty bin…", self.empty_bin, width=85)
        self.bin_empty.pack(side="left")

    def category_row(self, parent):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=(0, 4), pady=(3, 4))
        row.grid_columnconfigure(0, weight=1)
        ctk.CTkFrame(parent, fg_color=self.p["BORDER"], height=1, corner_radius=0).pack(
            fill="x", padx=(0, 4)
        )
        return row

    def build_review(self):
        p = self.p
        toolbar = ctk.CTkFrame(self.review, fg_color="transparent")
        toolbar.pack(fill="x", pady=(0, 6))
        self.button(toolbar, "Back", lambda: self.show_view("overview"), width=60).pack(side="left", padx=(0, 6))
        self.review_label = self.label(toolbar, "Review files", font=("Segoe UI", 14, "bold"))
        self.review_label.pack(side="left")
        self.filter = self.menu(toolbar, ["All files", *(title for title, _ in CATEGORIES.values())],
                                lambda _: self.change_page(0, reset=True))
        self.filter.configure(width=150)
        self.filter.pack(side="right")
        buttons = ctk.CTkFrame(self.review, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", pady=(7, 0))
        self.recycle_button = self.button(buttons, "Recycle selected", lambda: self.confirm_action(False), width=112)
        self.recycle_button.pack(side="left", padx=(0, 6))
        self.delete_button = self.button(buttons, "Permanently delete…", lambda: self.confirm_action(True), width=145)
        self.delete_button.configure(fg_color=p["BUTTON"])
        self.delete_button.pack(side="left")
        self.previous = self.button(buttons, "‹", lambda: self.change_page(-1), width=32)
        self.next = self.button(buttons, "›", lambda: self.change_page(1), width=32)
        self.page_label = self.label(buttons, "", p["MUTED"])
        self.next.pack(side="right")
        self.page_label.pack(side="right", padx=5)
        self.previous.pack(side="right")
        frame = ctk.CTkFrame(self.review, fg_color=p["CARD"], corner_radius=11)
        frame.pack(fill="both", expand=True)
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        style = ttk.Style(self)
        style.configure("Cleaner.Treeview", background=p["CARD"], fieldbackground=p["CARD"],
                        foreground=p["TEXT"], rowheight=31, borderwidth=0, font=("Segoe UI", 10))
        style.configure("Cleaner.Treeview.Heading", background=p["SIDEBAR"], foreground=p["MUTED"])
        style.map("Cleaner.Treeview", background=[("selected", p["ACTIVE"])],
                  foreground=[("selected", p["TEXT"])])
        self.table = ttk.Treeview(frame, columns=("use", "path", "size"), show="headings", height=4,
                                 style="Cleaner.Treeview", selectmode="browse")
        self.table.column("use", width=110, stretch=False)
        self.table.column("path", width=640)
        self.table.column("size", width=95, stretch=False, anchor="e")
        self.table.grid(row=0, column=0, sticky="nsew", padx=(7, 0), pady=(7, 0))
        vertical = ctk.CTkScrollbar(frame, command=self.table.yview, button_color=p["BORDER"],
                                     button_hover_color=p["MUTED"])
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ctk.CTkScrollbar(
            frame, orientation="horizontal", command=self.table.xview, button_color=p["BORDER"],
            button_hover_color=p["MUTED"]
        )
        horizontal.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.table.bind("<Button-1>", self.click_candidate)
        self.table.bind("<space>", self.keyboard_toggle)
        self.table.bind("<<TreeviewSelect>>", lambda _: self.show_detail())
        self.detail_text = tk.StringVar(self)
        self.detail = ctk.CTkEntry(
            self.review, textvariable=self.detail_text, state="readonly",
            fg_color=p["BG"], border_color=p["BORDER"], text_color=p["TEXT"]
        )
        self.detail.pack(fill="x", pady=(6, 0))

    def show_view(self, view):
        self.view = view
        self.overview.pack_forget()
        self.review.pack_forget()
        panel = self.overview if view == "overview" else self.review
        panel.pack(fill="both", expand=True)
        if view != "overview":
            self.render_review()
        self.refresh_controls()

    def open_review(self):
        self.page = 0
        self.show_view("preview")

    def toggle_category(self, key):
        if self.job or not self.scan_result or self.scan_result.cancelled:
            return
        files = self.grouped.get(key, [])
        if self.category_widgets[key][0].get():
            self.selected.update(files)
        else:
            self.selected.difference_update(files)
        self.refresh_controls()

    def refresh_controls(self):
        busy = self.job is not None
        ready = bool(self.scan_result and not self.scan_result.cancelled and not busy)
        selected_size = sum(file.size for file in self.selected)
        total_size = sum(self.category_sizes.values()) if hasattr(self, "category_sizes") else 0
        self.selected_size.configure(text=format_size(selected_size) if selected_size else "0 B")
        self.selected_count.configure(text=tr('{0} files selected', Formatted(len(self.selected), ',')))
        self.selection_share.set(selected_size / total_size if total_size else 0)
        for key, (check, size) in self.category_widgets.items():
            files = self.grouped.get(key, [])
            check.configure(state="normal" if ready and files else "disabled")
            if files and self.selected.issuperset(files):
                check.select()
            else:
                check.deselect()
            total = self.category_sizes.get(key, 0) if self.scan_result else None
            size.configure(text=format_size(total) if total is not None else "—")
        self.scan_button.configure(state="disabled" if busy else "normal")
        stop_ready = busy and not self.cancel.is_set()
        self.stop_button.configure(state="normal" if stop_ready else "disabled")
        if self.report is not None and self.view != "report":
            self.report_button.pack(side="left")
        else:
            self.report_button.pack_forget()
        self.report_button.configure(state="disabled" if busy else "normal")
        self.review_button.configure(state="normal" if not busy and self.scan_result else "disabled")
        allowed = ready and self.view == "preview" and bool(self.selected)
        for button in (self.recycle_button, self.delete_button):
            button.configure(state="normal" if allowed else "disabled")
        if self.bin_info is None:
            bin_label = "Size unavailable" if self.scan_result else "Scan to show size"
        else:
            bin_label = tr('{0} items · {1}', Formatted(self.bin_info[0], ','), format_size(self.bin_info[1]))
        self.bin_size.configure(text=bin_label)
        self.bin_open.configure(state="disabled" if busy else "normal")
        self.bin_empty.configure(state="normal" if self.bin_info and self.bin_info[0] and not busy else "disabled")

    def filtered_files(self):
        if not self.scan_result:
            return []
        choice = self.filter.get()
        if choice == "All files":
            return self.scan_result.files
        for key, (title, _) in CATEGORIES.items():
            if choice == title:
                return self.grouped.get(key, [])
        return []

    def render_review(self):
        self.table.delete(*self.table.get_children())
        self.detail_text.set("")
        report = self.view == "report"
        if report:
            self.filter.pack_forget()
            self.review_label.configure(text="Cleanup report")
            files = self.report.outcomes
        else:
            self.filter.pack(side="right")
            self.review_label.configure(text="Review files")
            files = self.filtered_files()
        self.table.heading("use", text="Outcome" if report else "Selected")
        self.table.heading("path", text="Full path")
        self.table.heading("size", text="Reclaimed" if report else "Size")
        pages = max(1, (len(files) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        start = self.page * PAGE_SIZE
        self.visible = files[start:start + PAGE_SIZE]
        for index, file in enumerate(self.visible):
            if report:
                state = tr(file.status)
                size = format_size(file.reclaimed) if file.reclaimed else "—"
            else:
                state = tr("✓  Yes" if file in self.selected else "○  No")
                size = format_size(file.size)
            self.table.insert("", "end", iid=str(index), values=(state, file.path, size))
        self.table.yview_moveto(0)
        self.page_label.configure(text=f"{self.page + 1} / {pages}")
        self.previous.configure(state="normal" if self.page else "disabled")
        self.next.configure(state="normal" if self.page + 1 < pages else "disabled")

    def change_page(self, delta, reset=False):
        self.page = 0 if reset else self.page + delta
        self.render_review()

    def click_candidate(self, event):
        if self.table.identify_column(event.x) == "#1":
            row = self.table.identify_row(event.y)
            if row:
                self.table.selection_set(row)
                self.toggle_candidate(row)
                return "break"

    def keyboard_toggle(self, _):
        selected = self.table.selection()
        if selected:
            self.toggle_candidate(selected[0])
        return "break"

    def toggle_candidate(self, row):
        if self.view != "preview" or self.job or not self.scan_result or self.scan_result.cancelled:
            return
        file = self.visible[int(row)]
        if file in self.selected:
            self.selected.remove(file)
        else:
            self.selected.add(file)
        self.table.set(row, "use", tr("✓  Yes" if file in self.selected else "○  No"))
        self.refresh_controls()

    def show_detail(self):
        selected = self.table.selection()
        if selected and int(selected[0]) < len(self.visible):
            item = self.visible[int(selected[0])]
            text = item.path
            if self.view == "report" and item.detail:
                text += f"  —  {resolve(item.detail)}"
            self.detail_text.set(text)

    def language_changed(self):
        if self.view != "overview":
            self.show_detail()

    def show_report(self):
        if self.report is None:
            return
        self.page = 0
        self.show_view("report")

    def start_scan(self):
        if self.job:
            return
        self.selected.clear()
        self.report = None
        self.bin_reviewed = False
        cancel, events = self.cancel, self.events
        self.start_job("scan", lambda: scan_and_query(cancel, events))

    def confirm_action(self, permanent):
        if self.job or self.view != "preview" or not self.scan_result or self.scan_result.cancelled:
            return
        selected = tuple(file for file in self.scan_result.files if file in self.selected)
        if not confirm_cleanup(self, selected, permanent):
            return
        cancel, events = self.cancel, self.events
        self.start_job("clean", lambda: perform_cleanup(selected, permanent, cancel, events))

    def review_bin(self):
        try:
            subprocess.Popen(["explorer.exe", "shell:RecycleBinFolder"])
        except OSError as error:
            messagebox.showerror("Could not open Recycle Bin", str(error), parent=self)
        else:
            self.bin_reviewed = True
            self.status.configure(text="Review the Recycle Bin in File Explorer before emptying it.")

    def empty_bin(self):
        if self.job or not self.bin_info or not self.bin_info[0]:
            return
        if not self.bin_reviewed:
            self.review_bin()
            return
        if not confirm_empty_bin(self, self.bin_info):
            return
        self.bin_reviewed = False
        cancel, events = self.cancel, self.events
        expected, owner = self.bin_info, self.winfo_id()
        self.start_job("bin", lambda: perform_bin_cleanup(expected, owner, cancel, events))

    def start_job(self, kind, work):
        self.cancel.clear()
        self.job = kind
        self.status.configure(text={
            "scan": "Scanning allowlisted locations…",
            "clean": "Processing selected files…",
            "bin": "Follow the Windows Recycle Bin confirmation.",
        }[kind], text_color=self.p["MUTED"])
        self.refresh_controls()
        events = self.events

        def worker():
            try:
                events.put(("done", work()))
            except Exception as error:
                events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=False, name=f"Smart Cleaner {kind}").start()
        self.timer = self.after(80, self.poll)

    def stop(self):
        self.cancel.set()
        status = "Use Cancel in the Windows dialog if it is open." if self.job == "bin" else "Cancelling…"
        self.status.configure(text=status)
        self.refresh_controls()

    def poll(self):
        while True:
            try:
                event, data = self.events.get_nowait()
            except queue.Empty:
                self.timer = self.after(80, self.poll)
                return
            if event == "status":
                if not self.cancel.is_set():
                    self.status.configure(text=data)
                continue
            self.timer = self.job = None
            if event == "error":
                self.status.configure(text="Operation failed", text_color=self.p["PURPLE"])
                messagebox.showerror("Smart Cleaner", data, parent=self)
                self.refresh_controls()
                return
            self.finish(data)
            return

    def finish(self, payload):
        scan, self.bin_info, bin_error, report, bin_report = payload
        self.bin_reviewed = False
        self.scan_result = scan
        self.selected.clear()
        self.grouped = {key: [] for key in CATEGORIES}
        self.category_sizes = dict.fromkeys(CATEGORIES, 0)
        for file in scan.files:
            self.grouped[file.category].append(file)
            self.category_sizes[file.category] += file.size
        self.report = report
        if report is not None:
            counts = report.counts
            status = (tr('{0} deleted · {1} recycled ({2}) · {3} reclaimed', Formatted(counts['Deleted'], ','), Formatted(counts['Recycled'], ','), format_size(report.recycled_bytes), format_size(report.reclaimed)))
            extra = (tr('{0} skipped · {1} errors · {2} not processed', Formatted(counts['Skipped'], ','), Formatted(counts['Error'], ','), Formatted(report.remaining, ',')))
            if report.cancelled:
                extra = tr("Cancelled · {0}", extra)
            self.show_report()
        elif bin_report is not None:
            status = (tr('{0} removed from Recycle Bin · {1} reported reclaimed', Formatted(bin_report.removed, ','), format_size(bin_report.reclaimed)))
            extra = bin_report.note or tr('{0} items remain', Formatted(bin_report.remaining, ','))
            self.show_view("overview")
        else:
            status = "Scan cancelled · partial preview only" if scan.cancelled else "Scan complete"
            extra = tr('{0} checked · {1} skipped · {2} errors', Formatted(scan.checked, ','), Formatted(scan.skipped, ','), Formatted(scan.errors, ','))
            if bin_error:
                extra = tr("{0} · Recycle Bin unavailable", extra)
            self.show_view("overview")
        self.status.configure(text=tr('{0}\n{1}', tr(status), tr(extra)), justify="left",
                              text_color=self.p["MUTED"] if scan.cancelled else self.p["GREEN"])
        self.refresh_controls()

    def destroy(self):
        self.cancel.set()
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        super().destroy()


def scan_and_query(cancel, events, rules=None, report=None, bin_report=None):
    rules = windows_rules() if rules is None else rules
    scan = scan_files(rules, cancel, lambda checked, found: events.put((
        "status", tr('Scanning · {0} checked · {1} eligible', Formatted(checked, ','), Formatted(found, ','))
    )))
    bin_error = None
    try:
        info = query_bin()
    except OSError as error:
        bin_error = str(error)
        info = None
    return scan, info, bin_error, report, bin_report


def perform_cleanup(selected, permanent, cancel, events):
    rules = windows_rules()
    report = clean_files(rules, selected, permanent, cancel, lambda checked, total: events.put((
        "status", tr('Processing · {0} of {1} files', Formatted(checked, ','), Formatted(total, ','))
    )))
    # Rescan only after a completed operation. Cancel also stops the follow-up scan.
    return scan_and_query(cancel, events, rules=rules, report=report)


def perform_bin_cleanup(expected, owner, cancel, events):
    result = clean_recycle_bin(expected, owner, cancel)
    return scan_and_query(cancel, events, bin_report=result)
