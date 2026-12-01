import os
import queue
import threading

from core.fps_probe import LOG_DIR, diagnose
from core.i18n import Literal, tr
from ui.localized import ctk, tk
from pages.gaming_base import GamingPage as BaseGamingPage
from pages.game_library import GameLibrary

from ui.overlay import (
    PerformanceOverlay,
    DEFAULTS,
    load_options,
    save_options
)


class GamingPage(BaseGamingPage):

    def __init__(self, parent, palette, monitor):

        super().__init__(
            parent, palette, monitor
        )

        self.overlay_options = load_options()

        self.option_vars = {}
        self.settings_open = False
        self.fps_window = None

        ctk.CTkButton(
            self.session_button.master, text="FPS Diagnostics", command=self.open_fps_diagnostics,
            fg_color=palette["BUTTON"], hover_color=palette["HOVER"], text_color=palette["TEXT"]
        ).grid(row=3, column=1, padx=(0, 18), pady=(0, 12), sticky="e")
        self.status.configure(justify="left")
        self.session_button.master.bind("<Configure>", self.fit_capture_status)

        self.build_overlay_settings()
        self.details_game = None
        self.detail_auto_pid = None
        first = self.scroll.winfo_children()[0]
        toolbar = ctk.CTkFrame(self.scroll, fg_color="transparent")
        toolbar.pack(before=first, fill="x", pady=(0, 9))
        ctk.CTkButton(toolbar, text="Back to game library", width=0, height=32,
                      fg_color=palette["BUTTON"], hover_color=palette["HOVER"],
                      text_color=palette["TEXT"], command=self.show_game_library).pack(side="left")
        self.detail_title = self.label(toolbar, "", 16, palette["PURPLE"], True)
        self.detail_title.configure(wraplength=440, justify="left")
        self.detail_title.pack(side="left", padx=12)
        self.detail_notice = self.label(self.scroll, "", 12, palette["MUTED"])
        self.detail_notice.pack(before=first, anchor="w", pady=(0, 6))
        self.library = GameLibrary(self, palette, self.open_game_details, self.open_monitoring_details)
        self.show_game_library()

    def show_game_library(self):
        self.scroll.pack_forget()
        self.library.pack(fill="both", expand=True)
        self.library.request_scan()

    def show_details(self):
        self.library.pack_forget()
        self.scroll.pack(fill="both", expand=True)
        self.render(self.last_data, self.paused)

    def open_monitoring_details(self):
        self.details_game = None
        self.detail_title.configure(text="")
        self.detail_notice.configure(text="")
        self.show_details()

    def open_game_details(self, game, running):
        self.details_game = game
        self.detail_title.configure(text=Literal(game.title))
        self.detail_notice.configure(text="")
        if not self.monitor.active:
            self.select_library_process(game, running)
        elif running is None or self.monitor.pid != running.pid:
            self.detail_auto_pid = self.selected_pid
            self.detail_notice.configure(text="Another game is being monitored. Stop that session to switch games.")
        self.show_details()

    def select_library_process(self, game, running):
        self.selected_game = running.name if running else game.title
        self.selected_pid = running.pid if running else None
        self.selected_created = running.created if running else None
        self.detail_auto_pid = self.selected_pid

    def toggle_session(self):
        if not self.monitor.active and self.details_game is not None and (
            self.selected_pid is None or self.selected_pid == self.detail_auto_pid
        ):
            target = self.library.running.get(self.details_game.key)
            if target is None:
                self.status.configure(text="Start the game or choose a running process.")
                return
            self.select_library_process(self.details_game, target)
        self.detail_notice.configure(text="")
        super().toggle_session()

    def fit_capture_status(self, event):
        self.status.configure(wraplength=max(100, event.width - 44))

    def open_fps_diagnostics(self):
        if self.fps_window is not None and self.fps_window.winfo_exists():
            self.fps_window.deiconify()
            self.fps_window.lift()
            return
        window = self.fps_window = ctk.CTkToplevel(self, fg_color=self.p["BG"])
        window.title("FPS Diagnostics")
        window.geometry("720x490")
        window.minsize(520, 360)
        window.transient(self.winfo_toplevel())
        self.label(window, "FPS Diagnostics", 22, bold=True).pack(anchor="w", padx=16, pady=(12, 4))
        self.label(window, "Keep the selected game rendering during the test.", 13, self.p["MUTED"]).pack(
            anchor="w", padx=16
        )
        footer = ctk.CTkFrame(window, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=16, pady=10)
        output = ctk.CTkScrollableFrame(window, fg_color=self.p["CARD"])
        output.pack(fill="both", expand=True, padx=16, pady=(8, 0))
        messages = queue.SimpleQueue()
        pending = None

        def poll():
            nonlocal pending
            try:
                report = messages.get_nowait()
            except queue.Empty:
                pending = window.after(100, poll)
                return
            pending = None
            for child in output.winfo_children():
                child.destroy()
            for key, value in report:
                self.label(output, key, 12, self.p["MUTED"], True).pack(anchor="w", padx=8)
                caption = self.label(output, Literal(value) if type(value) is str else value, 13)
                caption.configure(wraplength=470, justify="left")
                caption.pack(anchor="w", padx=8, pady=(0, 8))
            run.configure(state="normal")

        def check():
            nonlocal pending
            if pending is not None:
                return
            for child in output.winfo_children():
                child.destroy()
            self.label(output, "Running FPS diagnostics...", 13).pack(anchor="w", padx=8, pady=8)
            run.configure(state="disabled")
            game, pid = self.selected_game, self.selected_pid
            threading.Thread(target=lambda: messages.put(diagnose(game, pid)), daemon=True).start()
            pending = window.after(100, poll)

        def open_logs():
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(LOG_DIR)

        def closed(event):
            if event.widget is window and pending is not None:
                window.after_cancel(pending)

        window.bind("<Destroy>", closed, add="+")
        run = ctk.CTkButton(footer, text="Run diagnostics", command=check, fg_color=self.p["ACTIVE"])
        run.pack(side="left", padx=(0, 8))
        ctk.CTkButton(footer, text="Open logs", command=open_logs, fg_color=self.p["BUTTON"]).pack(side="left")
        window.lift()
        check()

    # Панель настроек
    def build_overlay_settings(self):

        p = self.p

        self.settings_button = ctk.CTkButton(
            self.scroll,
            text="Customize overlay  +",
            height=42,
            corner_radius=10,
            fg_color=p["BUTTON"],
            hover_color=p["HOVER"],
            text_color=p["TEXT"],
            command=self.toggle_settings
        )

        self.settings_button.pack(
            after=self.overlay_button,
            fill="x",
            padx=5,
            pady=(0, 10)
        )

        self.settings_panel = self.card(
            self.scroll
        )

        panel = self.settings_panel

        self.label(
            panel,
            "Overlay customization",
            22,
            bold=True
        ).pack(
            anchor="w",
            padx=20,
            pady=(20, 2)
        )

        self.label(
            panel,
            "Personalize your gaming HUD",
            12,
            p["MUTED"]
        ).pack(
            anchor="w",
            padx=20,
            pady=(0, 18)
        )

        # Выбор отображаемых показателей
        self.label(
            panel,
            "VISIBLE METRICS",
            12,
            p["PURPLE"],
            True
        ).pack(
            anchor="w",
            padx=20
        )

        metrics = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )

        metrics.pack(
            fill="x",
            padx=20,
            pady=12
        )

        for column in range(2):
            metrics.grid_columnconfigure(
                column, weight=1
            )

        fields = [
            ("fps", "FPS"),
            ("frametime", "Frame time"),
            ("gpu_load", "GPU usage"),
            ("gpu_temp", "GPU temperature"),
            ("cpu_load", "CPU usage"),
            ("cpu_temp", "CPU temperature"),
            ("ram", "RAM usage"),
            ("vram", "VRAM usage")
        ]

        for i, (key, name) in enumerate(fields):

            variable = tk.BooleanVar(
                master=self,
                value=self.overlay_options[key]
            )

            self.option_vars[key] = variable

            checkbox = ctk.CTkCheckBox(
                metrics,
                text=name,
                variable=variable,
                fg_color=p["PURPLE"],
                hover_color=p["HOVER"],
                border_color=p["MUTED"],
                text_color=p["TEXT"],
                checkmark_color=p["BG"],
                command=lambda k=key: (
                    self.change_option(
                        k, self.option_vars[k].get()
                    )
                )
            )

            checkbox.grid(
                row=i // 2,
                column=i % 2,
                sticky="w",
                pady=8
            )

        self.separator(panel)

        # Поведение и оформление
        self.label(
            panel,
            "APPEARANCE & BEHAVIOR",
            12,
            p["PURPLE"],
            True
        ).pack(
            anchor="w",
            padx=20,
            pady=(10, 8)
        )

        switches = [
            ("title", "Show MoonSlide title"),
            ("transparent", "Transparent background"),
            ("topmost", "Always on top"),
            ("locked", "Lock position"),
            ("clickthrough", "Click-through")
        ]

        for key, name in switches:

            variable = tk.BooleanVar(
                master=self,
                value=self.overlay_options[key]
            )

            self.option_vars[key] = variable

            switch = ctk.CTkSwitch(
                panel,
                text=name,
                variable=variable,
                progress_color=p["PURPLE"],
                fg_color=p["BORDER"],
                text_color=p["TEXT"],
                command=lambda k=key: (
                    self.change_option(
                        k, self.option_vars[k].get()
                    )
                )
            )

            switch.pack(
                anchor="w",
                padx=20,
                pady=9
            )

        self.label(
            panel,
            "Disable Click-through to move the overlay.",
            11,
            p["MUTED"]
        ).pack(
            anchor="w",
            padx=20,
            pady=(0, 10)
        )

        self.separator(panel)

        # Прозрачность
        self.opacity_label = self.label(
            panel,
            tr('Opacity: {0}%', self.overlay_options['opacity']),
            14,
            bold=True
        )

        self.opacity_label.pack(
            anchor="w",
            padx=20,
            pady=(15, 5)
        )

        self.opacity_slider = ctk.CTkSlider(
            panel,
            from_=20,
            to=100,
            number_of_steps=16,
            progress_color=p["PURPLE"],
            button_color=p["PURPLE"],
            fg_color=p["BORDER"],
            command=self.change_opacity
        )

        self.opacity_slider.pack(
            fill="x",
            padx=20,
            pady=(0, 15)
        )

        self.opacity_slider.set(
            self.overlay_options["opacity"]
        )

        # Размер текста
        self.font_label = self.label(
            panel,
            tr('Font size: {0}', self.overlay_options['font_size']),
            14,
            bold=True
        )

        self.font_label.pack(
            anchor="w",
            padx=20,
            pady=(0, 5)
        )

        self.font_slider = ctk.CTkSlider(
            panel,
            from_=10,
            to=28,
            number_of_steps=18,
            progress_color=p["PURPLE"],
            button_color=p["PURPLE"],
            fg_color=p["BORDER"],
            command=self.change_font
        )

        self.font_slider.pack(
            fill="x",
            padx=20,
            pady=(0, 18)
        )

        self.font_slider.set(
            self.overlay_options["font_size"]
        )

        # Расположение элементов
        self.label(
            panel,
            "Overlay layout",
            14,
            bold=True
        ).pack(
            anchor="w",
            padx=20,
            pady=(0, 8)
        )

        self.layout_button = ctk.CTkSegmentedButton(
            panel,
            values=["Vertical", "Compact"],
            height=38,
            fg_color=p["BORDER"],
            selected_color=p["ACTIVE"],
            selected_hover_color=p["HOVER"],
            unselected_color=p["BUTTON"],
            unselected_hover_color=p["HOVER"],
            text_color=p["TEXT"],
            command=lambda value: (
                self.change_option("layout", value)
            )
        )

        self.layout_button.pack(
            fill="x",
            padx=20,
            pady=(0, 18)
        )

        self.layout_button.set(
            self.overlay_options["layout"]
        )

        self.separator(panel)

        # Нижние кнопки
        footer = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )

        footer.pack(
            fill="x",
            padx=20,
            pady=15
        )

        ctk.CTkButton(
            footer,
            text="Reset position",
            fg_color=p["BUTTON"],
            hover_color=p["HOVER"],
            text_color=p["TEXT"],
            command=self.reset_position
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="Reset all",
            fg_color=p["BUTTON"],
            hover_color=p["HOVER"],
            text_color=p["TEXT"],
            command=self.reset_options
        ).pack(side="right")

        self.settings_status = self.label(
            panel,
            "Settings are saved automatically",
            11,
            p["MUTED"]
        )

        self.settings_status.pack(
            pady=(0, 15)
        )

    # Разделитель
    def separator(self, parent):

        ctk.CTkFrame(
            parent,
            height=1,
            fg_color=self.p["BORDER"]
        ).pack(
            fill="x",
            padx=20,
            pady=8
        )

    # Открытие панели настроек
    def toggle_settings(self):

        self.settings_open = not self.settings_open

        if self.settings_open:

            self.settings_panel.pack(
                after=self.settings_button,
                fill="x",
                padx=5,
                pady=(0, 15)
            )

            self.settings_button.configure(
                text="Customize overlay  −"
            )

        else:

            self.settings_panel.pack_forget()

            self.settings_button.configure(
                text="Customize overlay  +"
            )

    # Изменение отдельной настройки
    def change_option(self, key, value):

        self.overlay_options[key] = value

        self.apply_overlay_settings()

    # Изменение прозрачности
    def change_opacity(self, value):

        value = int(value)

        self.opacity_label.configure(
            text=tr('Opacity: {0}%', value)
        )

        self.change_option("opacity", value)

    # Изменение размера текста
    def change_font(self, value):

        value = int(value)

        self.font_label.configure(
            text=tr('Font size: {0}', value)
        )

        self.change_option("font_size", value)

    # Применение и сохранение
    def apply_overlay_settings(self):

        error = None

        if self.overlay is not None:

            error = self.overlay.apply_settings()
            self.update_overlay()

        saved = save_options(
            self.overlay_options
        )

        if error:

            message = (
                "Click-through unavailable: "
                "see terminal"
            )

        elif not saved:
            message = "Could not save settings"

        else:
            message = "Settings saved"

        self.settings_status.configure(
            text=message
        )

    # Сброс положения
    def reset_position(self):

        self.overlay_options["x"] = 30
        self.overlay_options["y"] = 70

        self.apply_overlay_settings()

    # Сброс всех настроек
    def reset_options(self):

        self.overlay_options.clear()

        self.overlay_options.update(DEFAULTS)

        for key, variable in self.option_vars.items():

            variable.set(
                self.overlay_options[key]
            )

        self.opacity_slider.set(
            DEFAULTS["opacity"]
        )

        self.font_slider.set(
            DEFAULTS["font_size"]
        )

        self.layout_button.set(
            DEFAULTS["layout"]
        )

        self.opacity_label.configure(
            text=tr('Opacity: {0}%', DEFAULTS['opacity'])
        )

        self.font_label.configure(
            text=tr('Font size: {0}', DEFAULTS['font_size'])
        )

        self.apply_overlay_settings()

    # Новый игровой оверлей
    def toggle_overlay(self):

        if self.overlay is not None:

            self.close_overlay()
            return

        self.overlay = PerformanceOverlay(
            self,
            self.p,
            self.overlay_options,
            self.close_overlay
        )

        self.overlay_button.configure(
            text="Hide performance overlay"
        )

        self.apply_overlay_settings()

    # Обновление показателей
    def update_overlay(self):

        if self.overlay is None:
            return

        self.overlay.render(
            self.monitor,
            self.last_data,
            self.paused
        )
