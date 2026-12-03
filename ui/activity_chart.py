import math

from core.i18n import quantity, tr
from core.system import HISTORY_LIMIT
from ui.localized import ctk, tk


class ActivityChart(ctk.CTkFrame):
    def __init__(self, parent, palette):
        super().__init__(parent, fg_color=palette["CARD"], corner_radius=18,
                         border_width=1, border_color=palette["BORDER"])
        self.p = palette
        self.samples = {}
        self.series = {"CPU": palette["PURPLE"], "GPU": palette["GREEN"], "RAM": palette["BLUE"]}
        self.visible = set(self.series)
        self.ranges = {tr("{0} samples", size): size for size in (30, 60, HISTORY_LIMIT)}
        self.sample_limit = 60
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(12, 4))
        ctk.CTkLabel(header, text="Activity timeline", font=("Segoe UI", 16, "bold"),
                     text_color=palette["TEXT"]).pack(side="left")
        self.buttons = {}
        for name in reversed(self.series):
            button = ctk.CTkButton(header, text=name, width=48, height=28, corner_radius=8,
                                   hover_color=palette["HOVER"], command=lambda key=name: self.toggle(key))
            button.pack(side="right", padx=(5, 0))
            self.buttons[name] = button
            self.style_button(name)
        self.chart = tk.Canvas(self, height=152, width=1, bg=palette["CARD"], highlightthickness=0)
        self.chart.pack(fill="x", padx=16, pady=(0, 12))
        self.chart.bind("<Configure>", lambda _: self.draw())
        period = ctk.CTkOptionMenu(self, values=list(self.ranges), width=144, height=28,
                                   fg_color=palette["BUTTON"], button_color=palette["BORDER"],
                                   button_hover_color=palette["HOVER"], text_color=palette["TEXT"],
                                   dropdown_fg_color=palette["CARD"], dropdown_hover_color=palette["HOVER"],
                                   dropdown_text_color=palette["TEXT"], command=self.change_range)
        period.set(tr("{0} samples", self.sample_limit))
        period.pack(anchor="e", padx=16, pady=(0, 12))

    def change_range(self, choice):
        self.sample_limit = self.ranges[choice]
        self.draw()

    def style_button(self, name):
        active = name in self.visible
        self.buttons[name].configure(fg_color=self.p["ACTIVE"] if active else self.p["SIDEBAR"],
                                     text_color=self.series[name] if active else self.p["MUTED"])

    def toggle(self, name):
        self.visible.symmetric_difference_update({name})
        self.style_button(name)
        self.draw()

    def update_samples(self, cpu, gpu, ram):
        self.samples = {"CPU": tuple(cpu), "GPU": tuple(gpu), "RAM": tuple(ram)}
        self.draw()

    def draw(self):
        chart = self.chart
        chart.delete("all")
        left, top = 43, 12
        right, bottom = chart.winfo_width() - 8, chart.winfo_height() - 12
        if right <= left or bottom <= top:
            return
        for level in (0, 25, 50, 75, 100):
            y = bottom - (bottom - top) * level / 100
            chart.create_text(left - 8, y, text=quantity(level, "%", 0), anchor="e",
                              font=("Segoe UI", 9), fill=self.p["MUTED"])
            chart.create_line(left, y, right, y, fill=self.p["BORDER"])
        step = (right - left) / (self.sample_limit - 1)
        plotted = False
        for name, color in self.series.items():
            if name not in self.visible:
                continue
            values = self.samples.get(name, ())[-self.sample_limit:]
            points = []
            for index, value in enumerate(values):
                if value is None or not math.isfinite(value):
                    self.draw_segment(points, color)
                    points = []
                    continue
                x = right - (len(values) - 1 - index) * step
                y = bottom - (bottom - top) * min(100, max(0, value)) / 100
                points.extend((x, y))
                plotted = True
            self.draw_segment(points, color)
        if not plotted:
            message = "Waiting for activity data" if self.visible else "Select a metric to show its history"
            chart.create_text((left + right) / 2, (top + bottom) / 2, text=message,
                              fill=self.p["TEXT"], font=("Segoe UI", 11))

    def draw_segment(self, points, color):
        if len(points) > 2:
            self.chart.create_line(*points, fill=color, width=2)
        elif points:
            x, y = points
            self.chart.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline="")
