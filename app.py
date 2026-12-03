import sys
import webbrowser

from core.version import VERSION

from ui.localized import ctk, refresh_language, tk
from core.i18n import LANGUAGES, Literal, language, set_language, system_language, tr
from ui import theme
from ui.animation import Tween, animations_enabled
from ui.navigation_icons import NavigationIcon
from ui.theme_transition import ThemeTransition
from ui.wallpaper import Wallpaper, load_wallpaper
from ui.windows_branding import WindowsTray, brand_icon, set_taskbar_identity

from core.system import SystemMonitor
from core.processes import ProcessMonitor
from core.gaming import GamingMonitor
from core.storage import StorageMonitor

from pages.overview import OverviewPage
from pages.processes import ProcessesPage
from pages.gaming import GamingPage
from pages.storage import StoragePage
from pages.settings import SettingsPage


ctk.set_appearance_mode("dark")


class MoonSlide(ctk.CTk):

    def __init__(self):

        set_taskbar_identity()
        super().__init__()

        self.geometry("1180x800")
        self.minsize(1000, 650)

        settings = theme.read_settings()
        self.appearance = theme.load_appearance(settings)
        saved_language = settings.get("language")
        self.settings_saved = True
        if isinstance(saved_language, str) and saved_language in LANGUAGES:
            set_language(saved_language)
        else:
            set_language(system_language())
            try:
                theme.save_settings(self.appearance, language=language())
            except OSError:
                self.settings_saved = False
        self.title("MoonSlide Monitor")

        self.palette = self.appearance.palette()

        self.current_page = "Overview"
        self.visible_page = None
        self.page_motion = Tween(self)
        self.theme_transition = None
        self.paused = False
        self.closing = False
        self.tray = WindowsTray(self)

        # Модули мониторинга
        self.monitor = SystemMonitor()
        self.process_monitor = ProcessMonitor()
        self.gaming_monitor = GamingMonitor()
        self.storage_monitor = StorageMonitor()

        self.data = None

        self.build_interface()

        for index, name in enumerate(("Overview", "Processes", "Gaming", "Storage", "Settings"), 1):
            self.bind(f"<Control-Key-{index}>", lambda event, page=name: self.navigate_shortcut(event, page), add="+")

        self.after_idle(self.install_tray)
        self.after(1000, self.update_stats)

        self.protocol(
            "WM_DELETE_WINDOW",
            self.close_app
        )

    # Создание текста
    def label(
        self, parent, text,
        size=14, color=None, bold=False
    ):

        return ctk.CTkLabel(
            parent,
            text=text,
            text_color=color or self.palette["TEXT"],
            font=(
                "Segoe UI",
                size,
                "bold" if bold else "normal"
            )
        )

    # Создание интерфейса
    def build_interface(self, *, settings_position=None, pending=None):

        self.page_motion.cancel()
        self.visible_page = None
        for widget in self.winfo_children():
            if widget is not self.theme_transition:
                widget.destroy()

        p = self.palette

        self.configure(fg_color=p["BG"])

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.build_sidebar()

        workspace = ctk.CTkFrame(self, fg_color="transparent")
        workspace.grid(
            row=0,
            column=1,
            sticky="nsew",
            padx=24,
            pady=22
        )
        picture = None
        wallpaper = None
        if self.appearance.wallpaper:
            try:
                picture = load_wallpaper(self.appearance.wallpaper)
            except (ImportError, OSError, ValueError):
                pass
        if picture is not None:
            wallpaper = Wallpaper(workspace, height=106)
            wallpaper.set_image(picture, self.appearance.dim, p["BG"])
            wallpaper.place(x=0, y=0, relwidth=1, relheight=1)
        self.content = ctk.CTkFrame(workspace, fg_color="transparent")
        if picture is not None:
            self.content.pack(fill="both", expand=True, padx=12, pady=(100, 12))
        else:
            self.content.pack(fill="both", expand=True)

        # Все страницы MoonSlide
        self.pages = {

            "Overview": OverviewPage(
                self.content,
                self.palette,
                self.show_page
            ),

            "Processes": ProcessesPage(
                self.content,
                self.palette,
                self.process_monitor
            ),

            "Gaming": GamingPage(
                self.content,
                self.palette,
                self.gaming_monitor
            ),

            "Storage": StoragePage(
                self.content,
                self.palette,
                self.storage_monitor
            ),

            "Settings": SettingsPage(
                self.content,
                self.apply_appearance,
                self.apply_language
            )
        }

        settings = self.pages["Settings"]
        settings.set_current(self.appearance, self.settings_saved, picture, pending)

        self.show_page(self.current_page)
        if settings_position is not None:
            self.after_idle(lambda: settings.restore_scroll(settings_position) if settings.winfo_exists() else None)
        return wallpaper

    # Боковое меню
    def build_sidebar(self):

        p = self.palette

        sidebar = ctk.CTkFrame(
            self,
            width=205,
            corner_radius=0,
            fg_color=p["SIDEBAR"]
        )

        sidebar.grid(
            row=0,
            column=0,
            sticky="nsew"
        )

        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)

        # Логотип
        logo = ctk.CTkFrame(
            sidebar,
            fg_color="transparent"
        )

        logo.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=18,
            pady=(28, 4)
        )

        logo.brand_image = brand_icon(logo)
        if logo.brand_image is not None:
            tk.Label(logo, image=logo.brand_image, bg=p["SIDEBAR"], borderwidth=0,
                     highlightthickness=0).pack(side="left", padx=(0, 7))

        self.label(
            logo,
            "MoonSlide",
            21,
            bold=True
        ).pack(side="left")

        self.label(
            sidebar,
            "WORKSPACE",
            11,
            p["MUTED"],
            True
        ).grid(
            row=2,
            column=0,
            sticky="w",
            padx=22,
            pady=(26, 10)
        )

        # Навигация
        self.nav_buttons = {}
        self.nav_icons = {}

        navigation = [
            "Overview",
            "Processes",
            "Gaming",
            "Storage"
        ]

        for index, name in enumerate(navigation):

            self.nav_icons[name] = (
                NavigationIcon(sidebar, name, p["MUTED"]),
                NavigationIcon(sidebar, name, p["PURPLE"])
            )
            button = ctk.CTkButton(
                sidebar,
                text=name,
                image=self.nav_icons[name][0],
                compound="left",
                height=44,
                anchor="w",
                corner_radius=10,
                fg_color="transparent",
                hover_color=p["HOVER"],
                text_color=p["MUTED"],
                font=("Segoe UI", 14, "bold"),
                command=lambda n=name: self.show_page(n)
            )

            button.grid(
                row=index + 3,
                column=0,
                sticky="ew",
                padx=12,
                pady=3
            )

            self.nav_buttons[name] = button

        bottom = len(navigation) + 3

        sidebar.grid_rowconfigure(
            bottom + 1,
            weight=1
        )

        # Статус мониторинга
        self.status = self.label(
            sidebar,
            "",
            13,
            p["GREEN"]
        )

        self.status.grid(
            row=bottom,
            column=0,
            sticky="w",
            padx=22,
            pady=22
        )

        controls = ctk.CTkFrame(sidebar, fg_color="transparent")
        controls.grid(row=bottom + 2, column=0, sticky="ew", padx=12, pady=(0, 12))
        controls.grid_columnconfigure(0, weight=1)
        controls.grid_columnconfigure(1, weight=1)
        self.pause_button = ctk.CTkButton(
            controls,
            text="Pause",
            width=0,
            height=36,
            corner_radius=9,
            fg_color=p["BUTTON"],
            hover_color=p["HOVER"],
            text_color=p["TEXT"],
            command=self.toggle_pause
        )

        self.pause_button.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=(0, 6)
        )

        self.nav_icons["Settings"] = (
            NavigationIcon(sidebar, "Settings", p["PURPLE"]),
            NavigationIcon(sidebar, "Settings", p["PURPLE"])
        )
        self.nav_buttons["Settings"] = ctk.CTkButton(
            controls, text="Settings", image=self.nav_icons["Settings"][0], compound="left",
            width=101, height=36, corner_radius=9, border_width=1, border_color=p["PURPLE"],
            fg_color=p["BUTTON"], hover_color=p["HOVER"], text_color=p["TEXT"],
            font=("Segoe UI", 11, "bold"), command=lambda: self.show_page("Settings")
        )
        self.nav_buttons["Settings"].grid(row=0, column=1, sticky="e")

        for column, (caption, url) in enumerate((
            ("Telegram ↗", "https://t.me/Veskero4ek"),
            ("MoonWalk ↗", "https://github.com/kapft/MoonWalk"),
        )):
            ctk.CTkButton(
                controls, text=Literal(caption), width=0, height=28, corner_radius=8,
                fg_color="transparent", hover_color=p["HOVER"], text_color=p["MUTED"],
                font=("Segoe UI", 11), command=lambda link=url: webbrowser.open(link)
            ).grid(row=1, column=column, sticky="ew", padx=(0, 6) if column == 0 else 0, pady=(5, 0))

        self.label(
            sidebar,
            f"v{VERSION}",
            10,
            p["MUTED"]
        ).grid(
            row=bottom + 3,
            column=0,
            pady=(0, 24)
        )

        self.update_status()

    # Переключение страниц
    def navigate_shortcut(self, event, name):
        if self.theme_transition is None and event.widget.winfo_toplevel() is self:
            self.show_page(name)
            return "break"

    def show_page(self, name):

        self.current_page = name
        page = self.pages[name]
        if page is not self.visible_page:
            self.page_motion.cancel()
            previous = self.visible_page
            if previous is not None:
                previous.place_forget()
            self.visible_page = page
            page.place(x=0, y=0, relwidth=1, relheight=1)
            if self.theme_transition is None:
                offset = 14 if previous is not None else 8
                self.page_motion.start(
                    lambda progress: page.place_configure(y=round(offset * (1 - progress))),
                    duration=180
                )

        for page_name, button in self.nav_buttons.items():

            selected = page_name == name

            button.configure(
                image=self.nav_icons[page_name][selected],
                fg_color=(
                    self.palette["ACTIVE"]
                    if selected else self.palette["BUTTON"] if page_name == "Settings" else "transparent"
                ),
                text_color=(
                    self.palette["PURPLE"]
                    if selected
                    else self.palette["TEXT"] if page_name == "Settings" else self.palette["MUTED"]
                )
            )

        if name == "Overview":

            self.pages["Overview"].render(
                self.data,
                self.monitor.history
            )

        elif name == "Processes":

            if not self.paused:
                self.process_monitor.request()

            self.pages["Processes"].render()

        elif name == "Gaming":

            self.pages["Gaming"].render(
                self.data,
                self.paused
            )

        elif name == "Storage":

            if not self.paused:
                self.storage_monitor.request()

            self.pages["Storage"].render(
                self.paused
            )

    # Смена цветовой темы
    @property
    def theme_name(self):
        return self.appearance.name

    def apply_theme(self, name):
        self.apply_appearance(theme.Appearance(name))

    def apply_appearance(self, appearance, *, pending=None, animate=False):
        if self.theme_transition is not None:
            return
        position = self.pages["Settings"].scroll_position() if self.current_page == "Settings" else None
        palette = appearance.palette()
        transition = None
        if animate and animations_enabled():
            caption = (tr("Applying {0}…", Literal(appearance.name)) if appearance.name != self.appearance.name
                       else "Updating background…")
            transition = self.theme_transition = ThemeTransition(self, caption, palette)

        def finish():
            transition.destroy()
            self.theme_transition = None

        def apply():
            self.appearance = appearance
            self.palette = palette
            self.settings_saved = True
            try:
                theme.save_settings(appearance, language=language())
            except OSError:
                self.settings_saved = False
            try:
                wallpaper = self.build_interface(settings_position=position, pending=pending)
                if transition is not None:
                    self.update_idletasks()
                    if wallpaper is not None:
                        wallpaper.render_now()
                    self.update_idletasks()
                    transition.complete(finish)
            except Exception:
                if transition is not None:
                    finish()
                raise

        if transition is not None:
            transition.start(apply)
        else:
            self.after_idle(apply)

    def apply_language(self, code):
        if code not in LANGUAGES:
            return
        set_language(code)
        saved = True
        try:
            theme.save_settings(language=language())
        except OSError:
            saved = False
        refresh_language()
        self.pages["Settings"].update_language(saved)

    # Пауза мониторинга
    def toggle_pause(self):

        self.paused = not self.paused

        if not self.paused:
            self.monitor.reset_network()

        self.update_status()

        if self.current_page == "Storage":

            self.pages["Storage"].render(
                self.paused
            )

    def update_status(self):

        self.status.configure(
            text=(
                "●  Paused"
                if self.paused
                else "●  Live monitoring"
            ),
            text_color=(
                self.palette["MUTED"]
                if self.paused
                else self.palette["GREEN"]
            )
        )

        self.pause_button.configure(
            text=(
                "Resume"
                if self.paused
                else "Pause"
            )
        )

    # Обновление всех показателей
    def update_stats(self):

        if self.closing:
            return

        try:

            if not self.paused:

                self.data = self.monitor.sample()

                if self.current_page == "Overview":

                    self.pages["Overview"].render(
                        self.data,
                        self.monitor.history
                    )

                elif self.current_page == "Processes":

                    self.pages["Processes"].render()

                    self.process_monitor.request()

                elif self.current_page == "Storage":

                    self.pages["Storage"].render()

                    self.storage_monitor.request()

            # Gaming продолжает работать,
            # даже если открыта другая страница
            self.gaming_monitor.tick()

            gaming = self.pages["Gaming"]

            if (
                self.current_page == "Gaming"
                or gaming.overlay is not None
            ):

                gaming.render(
                    self.data,
                    self.paused
                )

        finally:

            if not self.closing:

                self.after(
                    1000,
                    self.update_stats
                )

    # Закрытие программы
    def close_app(self):

        if self.closing:
            return
        self.closing = True

        self.page_motion.cancel()
        self.tray.close()
        self.gaming_monitor.stop()
        self.monitor.close()

        self.destroy()

    def install_tray(self):
        if not self.closing:
            try:
                self.tray.install()
            except (AttributeError, OSError, tk.TclError):
                self.tray.close()


if __name__ == "__main__":

    if getattr(sys, "frozen", False) and sys.executable.lower().endswith("\\uninstall.exe"):
        from core.maintenance import launch_uninstaller

        launch_uninstaller()
        raise SystemExit(0)

    if len(sys.argv) == 2 and sys.argv[1] == "--purge-profile":
        from core.maintenance import purge_profile

        purge_profile()
        raise SystemExit(0)

    if len(sys.argv) == 2 and sys.argv[1] == "--close-installed":
        from core.maintenance import close_installed

        raise SystemExit(0 if close_installed() else 1)

    if len(sys.argv) == 3 and sys.argv[1] == "--install-check":
        from core.maintenance import install_report

        install_report(sys.argv[2])
        raise SystemExit(0)

    if len(sys.argv) == 3 and sys.argv[1] == "--gpu-probe":
        from core.gpu import write_probe

        write_probe(sys.argv[2])
        raise SystemExit(0)

    if len(sys.argv) == 3 and sys.argv[1] == "--diagnostics":
        from core.diagnostics import run_diagnostics

        raise SystemExit(run_diagnostics(MoonSlide, sys.argv[2]))

    app = MoonSlide()
    try:
        app.mainloop()
    except tk.TclError:
        if not app.closing:
            raise
