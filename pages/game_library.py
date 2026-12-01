import base64
import queue
import threading
import time
import zlib
from pathlib import Path

from core.game_artwork import COVER_HEIGHT, COVER_RADIUS, COVER_WIDTH, shell_image, steam_poster
from core.game_library import (
    canonical, custom_artwork, custom_games, discover, icon_executable, running_games,
    save_custom_artwork, save_custom_games,
)
from core.i18n import Literal, count, resolve, tr
from ui.animation import Tween
from ui.localized import ctk, filedialog, messagebox, tk
from ui.theme import blend


CARD_WIDTH = COVER_WIDTH + 4
CARD_HEIGHT = COVER_HEIGHT + 4
CARD_GAP = 12


class GameLibrary(ctk.CTkFrame):
    def __init__(self, parent, palette, open_game, open_monitoring):
        super().__init__(parent, fg_color="transparent")
        self.p = palette
        self.open_game = open_game
        self.paths = custom_games()
        self.custom_icons = custom_artwork()
        self.images = {}
        self.image_items = {}
        self.image_requests = {}
        self.pending_images = set()
        self.image_events = queue.SimpleQueue()
        self.loading_images = False
        self.games = ()
        self.running = {}
        self.cards = []
        self.columns = 0
        self.events = queue.SimpleQueue()
        self.busy = False
        self.reload = True
        self.loaded = False
        self.timer = None
        self.last_scan = 0

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", pady=(0, 16))
        ctk.CTkLabel(header, text="Game library", text_color=palette["TEXT"],
                     font=("Segoe UI", 30, "bold")).pack(anchor="w")
        ctk.CTkLabel(header, text="Installed games and live monitoring",
                     text_color=palette["MUTED"]).pack(anchor="w", pady=(0, 10))
        toolbar = ctk.CTkFrame(header, fg_color="transparent")
        toolbar.pack(fill="x")
        self.summary = ctk.CTkLabel(toolbar, text="Looking for installed games...", text_color=palette["MUTED"])
        self.summary.pack(side="left")
        for caption, action in (("Monitoring details", open_monitoring),
                                ("Scan for games", self.request_scan), ("Add game", self.add_game)):
            ctk.CTkButton(toolbar, text=caption, command=action, width=0, height=32,
                          fg_color=palette["ACTIVE"] if caption == "Add game" else palette["BUTTON"],
                          hover_color=palette["HOVER"], text_color=palette["TEXT"]).pack(
                side="right", padx=(6, 0)
            )
        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                             scrollbar_button_color=palette["BORDER"],
                                             scrollbar_button_hover_color=palette["MUTED"])
        self.scroll.pack(fill="both", expand=True)
        self.scroll.bind("<Configure>", self.resize, add="+")
        self.timer = self.after(80, self.poll)

    def request_scan(self):
        self.reload = True
        if self.loaded:
            self.images = {key: item for key, item in self.images.items() if item[1]}
            self.draw()
        if not self.busy:
            if self.timer is not None:
                self.after_cancel(self.timer)
            self.timer = self.after(30, self.poll)

    def poll(self):
        self.timer = None
        self.apply_images()
        try:
            games, running, paths = self.events.get_nowait()
        except queue.Empty:
            if self.busy:
                self.timer = self.after(100, self.poll)
                return
        else:
            self.busy = False
            if paths == self.paths:
                changed = (games, running) != (self.games, self.running) or not self.loaded
                self.games, self.running = games, running
                self.loaded = True
                if changed:
                    self.draw()
            else:
                self.reload = True
            self.timer = self.after(50 if self.reload else 2300, self.poll)
            return

        if not self.master.winfo_ismapped():
            self.timer = self.after(1500, self.poll)
            return
        full = self.reload or time.monotonic() - self.last_scan >= 45
        if full:
            self.last_scan = time.monotonic()
        paths, games, events = self.paths, self.games, self.events
        self.reload = False
        self.busy = True

        def worker():
            try:
                installed = discover(paths) if full else games
                active = running_games(installed)
            except Exception:
                installed, active = games, {}
            events.put((installed, active, paths))

        threading.Thread(target=worker, daemon=True, name="MoonSlide game library").start()
        self.timer = self.after(100, self.poll)

    def resize(self, event):
        if self.loaded and self.column_count(event.width) != self.columns:
            self.layout_cards(event.width)

    @staticmethod
    def column_count(width):
        return max(1, min(6, (width + CARD_GAP) // (CARD_WIDTH + CARD_GAP)))

    def layout_cards(self, width):
        self.columns = self.column_count(width)
        for index, card in enumerate(self.cards):
            row, column = divmod(index, self.columns)
            right_gap = CARD_GAP if column < self.columns - 1 else 0
            card.grid(row=row, column=column, sticky="nw", padx=(0, right_gap), pady=(0, CARD_GAP))

    def draw(self):
        self.cards.clear()
        self.image_items.clear()
        for child in self.scroll.winfo_children():
            child.destroy()
        self.summary.configure(text=tr("{0} games · {1} running", count(len(self.games)), count(len(self.running))))
        if not self.games:
            ctk.CTkLabel(self.scroll, text="No games found. Add a game or scan again.",
                         text_color=self.p["MUTED"]).grid(row=0, column=0, sticky="w", pady=14)
            return
        games = sorted(self.games, key=lambda game: (game.key not in self.running, game.title.casefold()))
        for game in games:
            self.add_card(game)
        self.layout_cards(self.scroll.winfo_width())
        self.load_images()

    def add_card(self, game):
        p = self.p
        active = game.key in self.running
        card = tk.Canvas(self.scroll, width=CARD_WIDTH, height=CARD_HEIGHT, bg=p["BG"],
                         borderwidth=0, highlightthickness=0, cursor="hand2", takefocus=True)
        self.cards.append(card)
        left = top = 1
        right, bottom = CARD_WIDTH - 1, CARD_HEIGHT - 1
        radius = COVER_RADIUS + 1
        outline = (left + radius, top, right - radius, top, right, top, right, top + radius,
                   right, bottom - radius, right, bottom, right - radius, bottom,
                   left + radius, bottom, left, bottom, left, bottom - radius,
                   left, top + radius, left, top, left + radius, top)
        card.create_polygon(outline, smooth=True, splinesteps=20, fill=p["CARD"])
        artwork = card.create_image(CARD_WIDTH // 2, CARD_HEIGHT // 2)
        initials = "".join(word[0].upper() for word in game.title.split()[:2]) or "?"
        color_keys = ("PURPLE", "BLUE", "GREEN", "TEXT")
        color = p[color_keys[zlib.crc32(game.key.encode("utf-8")) % len(color_keys)]]
        monogram = card.create_text(CARD_WIDTH // 2, CARD_HEIGHT // 2, text=Literal(initials),
                                    fill=color, font=("Segoe UI", 35, "bold"))
        title = card.create_text(CARD_WIDTH // 2, CARD_HEIGHT - 14, text=Literal(game.title),
                                 fill=p["TEXT"], width=COVER_WIDTH - 24, anchor="s",
                                 justify="center", font=("Segoe UI", 11, "bold"))
        border_color = p["GREEN"] if active else p["BORDER"]
        border = card.create_polygon(outline, smooth=True, splinesteps=20, fill="", outline=border_color)
        motion = Tween(card)
        hovered = focused = False

        def highlight(*, pointer=None, keyboard=None):
            nonlocal hovered, focused
            if pointer is not None:
                hovered = pointer
            if keyboard is not None:
                focused = keyboard
            start = card.itemcget(border, "outline")
            start_width = float(card.itemcget(border, "width"))
            finish = p["PURPLE"] if focused or (hovered and not active) else border_color
            width = 2 if hovered or focused else 1
            if start == finish and start_width == width and motion.job is None:
                return

            def render(amount):
                card.itemconfigure(border, outline=blend(start, finish, amount),
                                   width=start_width + (width - start_width) * amount)

            motion.start(render)

        card.bind("<Enter>", lambda _: highlight(pointer=True))
        card.bind("<Leave>", lambda _: highlight(pointer=False))
        card.bind("<FocusIn>", lambda _: highlight(keyboard=True))
        card.bind("<FocusOut>", lambda _: highlight(keyboard=False))
        card.bind("<Destroy>", lambda _: motion.cancel())
        for sequence in ("<Button-1>", "<Return>", "<space>"):
            card.bind(sequence, lambda _: self.open_game(game, self.running.get(game.key)))
        for sequence in ("<Button-3>", "<Shift-F10>"):
            card.bind(sequence, lambda event: self.cover_menu(event, game))
        if active:
            status = ctk.CTkLabel(card, text="✓ Running", fg_color=p["SIDEBAR"], text_color=p["GREEN"],
                                  corner_radius=10, height=24, padx=8, font=("Segoe UI", 10, "bold"))
            status.place(relx=1, x=-10, y=10, anchor="ne")
            status.bind("<Button-1>", lambda _: self.open_game(game, self.running.get(game.key)))
            status.bind("<Button-3>", lambda event: self.cover_menu(event, game))
        target = self.running.get(game.key)
        custom = self.custom_icons.get(game.key)
        executable = game.executable or (target.executable if target else None)
        key = (game.key, custom, game.cover, executable)
        self.image_items[key] = (card, artwork, monogram, title)
        if key in self.images:
            self.display_image(key)
        elif key not in self.pending_images:
            self.image_requests[key] = game

    def load_images(self):
        if self.loading_images or not self.image_requests:
            return
        requests = tuple(self.image_requests.items())
        self.image_requests.clear()
        self.pending_images.update(key for key, _ in requests)
        self.loading_images = True
        events = self.image_events

        def worker():
            try:
                for key, game in requests:
                    _, custom, cover, executable = key
                    png = None
                    full_cover = False
                    try:
                        if custom and Path(custom).is_file():
                            path = Path(custom)
                            full_cover = path.suffix.casefold() != ".ico"
                            png = shell_image(path, thumbnail=full_cover)
                        if not png and cover and cover.is_file():
                            png = shell_image(cover, thumbnail=True)
                            full_cover = bool(png)
                        if not png and game.steam_app_id:
                            try:
                                poster = steam_poster(game.steam_app_id)
                            except OSError:
                                poster = None
                            if poster:
                                png = shell_image(poster, thumbnail=True)
                                full_cover = bool(png)
                        if not png:
                            path = executable or icon_executable(game)
                            if path and path.is_file():
                                png = shell_image(path)
                                full_cover = False
                    except (OSError, ValueError):
                        pass
                    events.put((key, (png, full_cover)))
            finally:
                events.put((None, None))

        threading.Thread(target=worker, daemon=True, name="MoonSlide game artwork").start()

    def apply_images(self):
        while True:
            try:
                key, item = self.image_events.get_nowait()
            except queue.Empty:
                break
            if key is None:
                self.loading_images = False
                continue
            png, full_cover = item
            self.pending_images.discard(key)
            image = None
            if png:
                try:
                    image = tk.PhotoImage(master=self, data=base64.b64encode(png).decode("ascii"), format="png")
                except tk.TclError:
                    pass
            self.images[key] = (image, full_cover)
            self.display_image(key)
        self.load_images()

    def display_image(self, key):
        image, full_cover = self.images[key]
        items = self.image_items.get(key)
        if image is not None and items is not None:
            card, artwork, monogram, title = items
            card.itemconfigure(artwork, image=image)
            card.itemconfigure(monogram, state="hidden")
            if full_cover:
                card.itemconfigure(title, state="hidden")

    def cover_menu(self, event, game):
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label=resolve("Open details"), command=lambda: self.open_game(game, self.running.get(game.key)))
        menu.add_command(label=resolve("Choose game cover"), command=lambda: self.choose_cover(game))
        x = event.x_root if event.type != tk.EventType.KeyPress else event.widget.winfo_rootx()
        y = event.y_root if event.type != tk.EventType.KeyPress else event.widget.winfo_rooty()
        menu.bind("<Unmap>", lambda _: self.after_idle(menu.destroy), add="+")
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def choose_cover(self, game):
        value = filedialog.askopenfilename(parent=self.winfo_toplevel(), title=resolve("Choose game cover"),
                                          filetypes=[(resolve("Image files"), ("*.ico", "*.png", "*.jpg", "*.jpeg", "*.bmp"))])
        if not value:
            return
        icons = {**self.custom_icons, game.key: value}
        try:
            save_custom_artwork(icons)
        except OSError as error:
            messagebox.showerror("Could not save cover", str(error), parent=self.winfo_toplevel())
            return
        self.custom_icons = icons
        self.draw()

    def add_game(self):
        value = filedialog.askopenfilename(parent=self.winfo_toplevel(), title=resolve("Add game"),
                                          filetypes=[(resolve("Windows executable"), "*.exe")])
        if not value:
            return
        path = Path(value)
        if path.suffix.casefold() != ".exe" or not path.is_file():
            messagebox.showwarning("Add game", "Select an existing .exe file.", parent=self.winfo_toplevel())
            return
        if canonical(path) in {canonical(previous) for previous in self.paths}:
            return
        paths = (*self.paths, str(path))
        try:
            save_custom_games(paths)
        except OSError as error:
            messagebox.showerror("Could not save game", str(error), parent=self.winfo_toplevel())
            return
        self.paths = paths
        self.request_scan()

    def destroy(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        super().destroy()
