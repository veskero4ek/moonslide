from ui.localized import ctk, messagebox
import subprocess
from datetime import datetime
from core.i18n import tr



def modified_text(row):
    value = datetime.fromtimestamp(row.modified)
    return tr("{0}-{1}-{2} {3}", value.strftime("%Y"), value.strftime("%m"),
              value.strftime("%d"), value.strftime("%H:%M:%S"))


def open_file_location(parent, path):
    try:
        subprocess.Popen(f'explorer.exe /select,"{path}"')
    except OSError as error:
        messagebox.showerror("Could not open File Explorer", str(error), parent=parent)


class StorageToolWindow(ctk.CTkToplevel):
    def __init__(self, parent, palette):
        super().__init__(parent, fg_color=palette["BG"])
        self.p = palette

    def button(self, parent, text, command, **options):
        return ctk.CTkButton(
            parent, text=text, command=command, fg_color=self.p["ACTIVE"],
            hover_color=self.p["HOVER"], text_color=self.p["TEXT"], **options
        )

    def label(self, parent, text, color=None, **options):
        return ctk.CTkLabel(parent, text=text, text_color=color or self.p["TEXT"], **options)

    def metric(self, parent, column, title, color, row=0):
        card = ctk.CTkFrame(parent, fg_color=self.p["CARD"], corner_radius=12)
        card.grid(
            row=row, column=column, sticky="ew",
            padx=(0, 4) if column == 0 else (4, 0), pady=(6, 0) if row else 0
        )
        self.label(card, title, self.p["MUTED"]).pack(anchor="w", padx=12, pady=(6, 0))
        value = self.label(card, "0", color, font=("Segoe UI", 22, "bold"))
        value.pack(anchor="w", padx=12, pady=(0, 8))
        return value

    def entry(self, parent, placeholder):
        return ctk.CTkEntry(
            parent, placeholder_text=placeholder, fg_color=self.p["BG"],
            border_color=self.p["BORDER"], text_color=self.p["TEXT"],
            placeholder_text_color=self.p["MUTED"]
        )

    def menu(self, parent, values, command=None):
        return ctk.CTkOptionMenu(
            parent, values=values, command=command, fg_color=self.p["BUTTON"],
            button_color=self.p["ACTIVE"], button_hover_color=self.p["HOVER"],
            text_color=self.p["TEXT"], dropdown_fg_color=self.p["CARD"],
            dropdown_hover_color=self.p["HOVER"], dropdown_text_color=self.p["TEXT"]
        )
