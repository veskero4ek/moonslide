from dataclasses import replace
from pathlib import Path

from core.i18n import LANGUAGES, Literal, language
from ui.localized import ctk, filedialog, messagebox, tk
from ui import theme
from ui.wallpaper import Wallpaper, load_wallpaper


class ThemePreview(tk.Canvas):

    def __init__(self, parent, name, command):
        super().__init__(
            parent,
            width=286,
            height=174,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=True
        )

        self.name = name
        self.colors = theme.make_palette(name)
        self.command = command

        self.selected = False
        self.hovered = False
        self.focused = False

        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.select)
        self.bind("<Return>", self.select)
        self.bind("<space>", self.select)
        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<FocusIn>", lambda _: self.set_focus(True))
        self.bind("<FocusOut>", lambda _: self.set_focus(False))

    def select(self, event=None):
        self.command(self.name)

    def on_enter(self, event):
        self.hovered = True
        self.draw()

    def on_leave(self, event):
        self.hovered = False
        self.draw()

    def set_selected(self, selected):
        self.selected = selected
        self.draw()

    def set_focus(self, focused):
        self.focused = focused
        self.draw()

    # Скруглённый прямоугольник
    def rounded(self, x1, y1, x2, y2, r, **kwargs):

        r = min(r, (x2-x1)/2, (y2-y1)/2)

        points = [
            x1+r, y1,
            x1+r, y1,
            x2-r, y1,
            x2-r, y1,
            x2, y1,
            x2, y1+r,
            x2, y1+r,
            x2, y2-r,
            x2, y2-r,
            x2, y2,
            x2-r, y2,
            x2-r, y2,
            x1+r, y2,
            x1+r, y2,
            x1, y2,
            x1, y2-r,
            x1, y2-r,
            x1, y1+r,
            x1, y1+r,
            x1, y1
        ]

        return self.create_polygon(
            points,
            smooth=True,
            splinesteps=24,
            **kwargs
        )

    def draw(self, event=None):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 100 or height < 100:
            return

        p = self.colors
        accent = p["PURPLE"]
        outline = accent if self.selected or self.hovered or self.focused else p["BORDER"]
        self.rounded(2, 2, width - 2, height - 2, 15, fill=p["ACTIVE"] if self.selected else p["CARD"],
                     outline=outline, width=2 if self.selected else 1)

        left, top, right, bottom = 10, 10, width - 10, height - 55
        self.rounded(left, top, right, bottom, 9, fill=p["BG"], outline=p["BORDER"])
        self.rounded(left + 4, top + 4, right - 4, top + 19, 5, fill=p["SIDEBAR"], outline="")
        for x in range(left + 10, left + 27, 8):
            self.create_oval(x, top + 10, x + 3, top + 13, fill=accent, outline="")

        side = left + max(30, (right - left) * .24)
        self.rounded(left + 4, top + 22, side, bottom - 4, 5, fill=p["SIDEBAR"], outline="")
        for index in range(3):
            y = top + 30 + index * 12
            self.rounded(left + 8, y, side - 4, y + 6, 3,
                         fill=p["ACTIVE"] if index == 0 else p["BORDER"], outline="")
            if index == 0:
                self.create_oval(left + 11, y + 1, left + 15, y + 5, fill=accent, outline="")

        x1, x2 = side + 7, right - 5
        self.rounded(x1, top + 26, x1 + (x2 - x1) * .55, top + 30, 2, fill=p["TEXT"], outline="")
        self.rounded(x1, top + 36, x2, bottom - 22, 6, fill=p["CARD"], outline=p["BORDER"])
        chart_bottom = bottom - 28
        chart_width = x2 - x1 - 12
        self.create_line(x1 + 6, chart_bottom, x1 + 6 + chart_width * .3, chart_bottom - 10,
                         x1 + 6 + chart_width * .54, chart_bottom - 6, x2 - 6, top + 45,
                         fill=accent, width=2, smooth=True)
        midpoint = (x1 + x2) / 2
        for start, finish, color in ((x1, midpoint - 2, p["BUTTON"]), (midpoint + 2, x2, p["ACTIVE"])):
            self.rounded(start, bottom - 17, finish, bottom - 5, 5, fill=color, outline="")

        self.create_text(13, height - 37, text=self.name, fill=p["TEXT"],
                         font=("Segoe UI", 12, "bold"), anchor="w")
        for index, role in enumerate(("BG", "SIDEBAR", "CARD", "BUTTON", "PURPLE")):
            x = 13 + index * 16
            self.rounded(x, height - 22, x + 11, height - 11, 3,
                         fill=p[role], outline=p["MUTED"])
        if self.selected:
            x, y = width - 22, height - 37
            self.create_oval(x - 8, y - 8, x + 8, y + 8, fill=accent, outline="")
            self.create_line(x - 4, y, x - 1, y + 3, x + 4, y - 3, fill=p["BG"], width=2)


class SettingsPage(ctk.CTkFrame):

    def __init__(self, parent, on_change, on_language):
        super().__init__(
            parent,
            fg_color="transparent"
        )

        self.on_change = on_change
        self.on_language = on_language
        self.current = theme.Appearance()
        self.draft = self.current
        self.picture = None
        self.previews = {}
        self.labels = []
        self.language_buttons = {}

        # Прокрутка страницы
        self.scroll = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.MUTED
        )

        self.scroll.pack(fill="both", expand=True)

        self.add_label(
            self.scroll,
            "Settings",
            32,
            bold=True
        ).pack(anchor="w")

        self.add_label(
            self.scroll,
            "Make MoonSlide yours.",
            14,
            muted=True
        ).pack(anchor="w", pady=(2, 26))

        self.language_card = ctk.CTkFrame(self.scroll, corner_radius=14, fg_color=theme.CARD)
        self.language_card.pack(fill="x", padx=7, pady=(0, 18))
        self.add_label(self.language_card, "Language", 17, bold=True).pack(
            anchor="w", padx=16, pady=(10, 0)
        )
        self.add_label(self.language_card, "Choose your preferred language", 13, muted=True).pack(
            anchor="w", padx=16, pady=(0, 8)
        )
        for code, name in LANGUAGES.items():
            button = ctk.CTkButton(
                self.language_card, text=name, command=lambda selected=code: self.on_language(selected),
                height=37, anchor="w", corner_radius=8, border_width=1, font=("Segoe UI", 13, "bold")
            )
            button.pack(fill="x", padx=14, pady=(0, 6))
            self.language_buttons[code] = button
        self.language_status = self.add_label(self.language_card, "Language saved automatically", 11, muted=True)
        self.language_status.pack(anchor="w", padx=16, pady=(0, 6))

        # Раздел оформления
        self.add_label(
            self.scroll,
            "Appearance",
            23,
            bold=True
        ).pack(anchor="w")

        self.add_label(
            self.scroll,
            "Customize the look and feel of MoonSlide.",
            13,
            muted=True
        ).pack(anchor="w", pady=(3, 18))

        # Сетка карточек
        self.theme_grid = ctk.CTkFrame(
            self.scroll,
            fg_color="transparent"
        )

        # Use the cards' requested width, shrinking the grid only when space is limited.
        self.theme_grid.pack(anchor="w")

        for column in range(3):
            self.theme_grid.grid_columnconfigure(
                column,
                weight=1,
                uniform="themes"
            )

        for index, name in enumerate(theme.THEMES):

            preview = ThemePreview(
                self.theme_grid,
                name,
                self.select_theme
            )

            preview.grid(
                row=index//3,
                column=index%3,
                sticky="ew",
                padx=7,
                pady=8
            )

            self.previews[name] = preview

        self.photo_card = ctk.CTkFrame(self.scroll, corner_radius=16, border_width=1)
        self.photo_card.pack(fill="x", padx=7, pady=(8, 14))
        self.add_label(self.photo_card, "Background photo", 17, bold=True).pack(anchor="w", padx=16, pady=(14, 0))
        self.add_label(self.photo_card, "Display a photo behind the workspace.", 12, muted=True).pack(
            anchor="w", padx=16, pady=(0, 10)
        )
        self.photo_preview = Wallpaper(self.photo_card, height=106)
        self.photo_preview.pack(fill="x", padx=16)
        photo_controls = ctk.CTkFrame(self.photo_card, fg_color="transparent")
        photo_controls.pack(fill="x", padx=16, pady=(9, 0))
        self.choose_photo_button = ctk.CTkButton(photo_controls, text="Choose photo", width=106, height=32,
                                                command=self.choose_photo)
        self.choose_photo_button.pack(side="left")
        self.remove_photo_button = ctk.CTkButton(photo_controls, text="Remove photo", width=106, height=32,
                                                command=self.remove_photo)
        self.remove_photo_button.pack(side="left", padx=(8, 0))
        self.photo_name = self.add_label(self.photo_card, "", 12, muted=True)
        self.photo_name.pack(anchor="w", padx=16, pady=(5, 0))
        dim_row = ctk.CTkFrame(self.photo_card, fg_color="transparent")
        dim_row.pack(fill="x", padx=16, pady=(4, 12))
        self.add_label(dim_row, "Dim photo", 12).pack(side="left")
        self.dim_slider = ctk.CTkSlider(dim_row, from_=0, to=80, number_of_steps=80, command=self.change_dim)
        self.dim_slider.pack(side="left", fill="x", expand=True, padx=14)
        self.dim_value = self.add_label(dim_row, "", 12, muted=True)
        self.dim_value.pack(side="right")

        self.footer = ctk.CTkFrame(self, corner_radius=12, border_width=1)
        self.footer.pack(fill="x", pady=(8, 0), padx=(7, 0))
        self.status = self.add_label(self.footer, "", 12)
        self.status.pack(side="left", padx=12, pady=8)
        self.apply_button = ctk.CTkButton(self.footer, text="Apply appearance", height=34, width=128,
                                         command=self.apply_draft)
        self.apply_button.pack(side="right", padx=(6, 8), pady=8)
        self.reset = ctk.CTkButton(self.footer, text="Reset to default", height=34, width=118, command=self.reset_draft)
        self.reset.pack(side="right", pady=8)

    def add_label(self, parent, text, size, bold=False, muted=False):
        label = ctk.CTkLabel(parent, text=text,
                             font=("Segoe UI", size, "bold" if bold else "normal"),
                             text_color=theme.MUTED if muted else theme.TEXT)
        self.labels.append((label, muted))
        return label

    def choose_photo(self):
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(), title="Choose photo",
                                          filetypes=[("Image files", ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp"))])
        if not path:
            return
        try:
            self.picture = load_wallpaper(path)
        except (ImportError, OSError, ValueError):
            messagebox.showerror("Background photo", "Could not open this background photo.",
                                 parent=self.winfo_toplevel())
            return
        self.edit(wallpaper=path)

    def remove_photo(self):
        self.picture = None
        self.edit(wallpaper=None)

    def reset_draft(self):
        self.picture = None
        self.draft = theme.Appearance()
        self.refresh_editor()

    def select_theme(self, name):
        if self.current.name == name:
            return
        applied = replace(self.current, name=name)
        pending = replace(self.draft, name=name)
        self.on_change(applied, pending=(pending, self.picture), animate=True)

    def apply_draft(self):
        self.apply_button.configure(state="disabled")
        self.on_change(self.draft, animate=True)

    def edit(self, **changes):
        self.draft = replace(self.draft, **changes)
        self.refresh_editor()

    def change_dim(self, value):
        self.draft = replace(self.draft, dim=round(value))
        self.refresh_photo()
        self.refresh_status()

    def scroll_position(self):
        return self.scroll._parent_canvas.yview()[0]

    def restore_scroll(self, position):
        self.scroll._parent_canvas.yview_moveto(position)

    def set_current(self, appearance, saved=True, picture=None, pending=None):
        self.current = appearance
        self.draft, self.picture = pending if pending is not None else (appearance, picture)
        self.saved = saved
        p = appearance.palette()
        self.scroll.configure(scrollbar_button_color=p["BORDER"], scrollbar_button_hover_color=p["MUTED"])
        for label, muted in self.labels:
            label.configure(text_color=p["MUTED"] if muted else p["TEXT"])
        for panel in (self.photo_card, self.footer):
            panel.configure(fg_color=p["CARD"], border_color=p["BORDER"])
        for button in (self.choose_photo_button, self.remove_photo_button, self.reset):
            button.configure(fg_color=p["BUTTON"], hover_color=p["HOVER"], text_color=p["TEXT"])
        self.apply_button.configure(fg_color=p["ACTIVE"], hover_color=p["HOVER"], text_color=p["PURPLE"])
        self.dim_slider.configure(progress_color=p["PURPLE"], button_color=p["PURPLE"],
                                  button_hover_color=p["TEXT"], fg_color=p["BORDER"])
        self.update_language(saved)
        self.refresh_editor()

    def refresh_editor(self):
        p = self.current.palette()
        for name, preview in self.previews.items():
            preview.configure(bg=p["BG"])
            preview.set_selected(name == self.draft.name)
        self.dim_slider.set(self.draft.dim)
        self.refresh_photo()
        self.refresh_status()

    def refresh_photo(self):
        path = self.draft.wallpaper
        if self.picture is not None and path:
            name = Path(path).name
            caption = Literal(name if len(name) <= 64 else name[:61] + "…")
        else:
            caption = "Background photo unavailable" if path else "No photo selected"
        self.photo_name.configure(text=caption)
        self.dim_slider.configure(state="normal" if self.picture is not None else "disabled")
        self.remove_photo_button.configure(state="normal" if path else "disabled")
        self.dim_value.configure(text=Literal(f"{self.draft.dim}%"))
        self.photo_preview.set_image(self.picture, self.draft.dim, self.draft.palette()["BG"])

    def refresh_status(self):
        changed = self.draft != self.current
        self.apply_button.configure(state="normal" if changed or not self.saved else "disabled")
        caption = "Appearance changes to apply" if changed else "Appearance saved" if self.saved else "Not saved"
        self.status.configure(text=caption)

    def update_language(self, saved=True):
        palette = self.current.palette()
        self.language_card.configure(fg_color=palette["CARD"])
        for code, button in self.language_buttons.items():
            selected = language() == code
            name = LANGUAGES[code]
            button.configure(
                text=Literal(f"{code.upper()}   {name}" + ("   ✓" if selected else "")),
                fg_color=palette["ACTIVE"] if selected else palette["SIDEBAR"],
                border_color=palette["PURPLE"] if selected else palette["BORDER"],
                text_color=palette["PURPLE"] if selected else palette["TEXT"],
                hover_color=palette["HOVER"]
            )
        self.language_status.configure(text="Language saved automatically" if saved else "Could not save language")
