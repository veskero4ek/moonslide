import ctypes
import os
from ctypes import wintypes as w

from core.i18n import Literal
from ui.animation import Tween
from ui.localized import tk
from ui.windows_branding import GA_ROOT, brand_icon, winapi


class ThemeTransition(tk.Toplevel):
    def __init__(self, parent, status, palette):
        super().__init__(parent, bg=palette["BG"])
        self.withdraw()
        self.transient(parent)
        self.overrideredirect(True)
        self.owner = parent
        self.progress = 0.0
        self.motion = Tween(self)
        canvas = self.canvas = tk.Canvas(self, bg=palette["BG"], highlightthickness=0, borderwidth=0)
        canvas.pack(fill="both", expand=True)
        self.brand = brand_icon(canvas, size=60)
        self.medallion = canvas.create_oval(0, 0, 0, 0, width=2, fill=palette["CARD"], outline=palette["PURPLE"])
        self.mark = canvas.create_image(0, 0, image=self.brand) if self.brand is not None else None
        self.brand_title = canvas.create_text(0, 0, text=Literal("MoonSlide"), fill=palette["TEXT"],
                                              font=("Segoe UI", 26, "bold"))
        self.status = canvas.create_text(0, 0, text=status, fill=palette["MUTED"], font=("Segoe UI", 12))
        self.track = canvas.create_line(0, 0, 0, 0, width=4, capstyle="round", fill=palette["BORDER"])
        self.indicator = canvas.create_line(0, 0, 0, 0, width=4, capstyle="round", fill=palette["PURPLE"])
        self.owner_binding = parent.bind("<Configure>", self.owner_moved, add="+")
        canvas.bind("<Configure>", lambda _: self.draw(self.progress))

    def start(self, apply):
        self.sync_geometry()
        self.attributes("-alpha", 0.0)
        self.deiconify()
        self.update_idletasks()
        self.sync_geometry()
        self.lift()
        self.update_idletasks()
        self.attributes("-alpha", 1.0)
        self.focus_set()
        self.motion.start(lambda progress: self.draw(.45 * progress), duration=110, on_complete=apply)

    def owner_moved(self, event):
        if event.widget is self.owner and self.winfo_ismapped():
            self.sync_geometry()

    def sync_geometry(self):
        x, y = self.owner.winfo_rootx(), self.owner.winfo_rooty()
        width, height = self.owner.winfo_width(), self.owner.winfo_height()
        if os.name == "nt" and self.winfo_ismapped():
            user = ctypes.windll.user32
            ancestor = winapi(user, "GetAncestor", w.HWND, w.HWND, w.UINT)
            hwnd = ancestor(self.winfo_id(), GA_ROOT)
            position = winapi(user, "SetWindowPos", w.BOOL, w.HWND, w.HWND, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT)
            no_zorder_or_activation = 0x0004 | 0x0010
            if hwnd and position(hwnd, None, x, y, width, height, no_zorder_or_activation):
                return
        self.geometry(f"{width}x{height}{x:+d}{y:+d}")

    def draw(self, progress):
        self.progress = progress
        canvas = self.canvas
        x, y = canvas.winfo_width() / 2, canvas.winfo_height() / 2
        mark_y = y - 69 + 5 * progress
        canvas.coords(self.medallion, x - 43, mark_y - 43, x + 43, mark_y + 43)
        if self.mark is not None:
            canvas.coords(self.mark, x, mark_y)
        canvas.coords(self.brand_title, x, y + 2)
        canvas.coords(self.status, x, y + 34)
        canvas.coords(self.track, x - 64, y + 66, x + 64, y + 66)
        canvas.coords(self.indicator, x - 64, y + 66, x - 56 + 120 * progress, y + 66)

    def complete(self, reveal):
        self.motion.start(lambda progress: self.draw(.45 + .55 * progress),
                          duration=165, on_complete=reveal)

    def destroy(self):
        self.motion.cancel()
        self.owner.unbind("<Configure>", self.owner_binding)
        super().destroy()
