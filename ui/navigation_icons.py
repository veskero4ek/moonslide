import math
import tkinter as tk

import customtkinter as ctk


def gear_outline():
    points = []
    for tooth in range(8):
        for offset, radius in ((-0.4, 7.7), (-0.23, 10), (0.23, 10), (0.4, 7.7)):
            angle = (tooth + offset) * math.tau / 8
            points.append((12 + radius * math.cos(angle), 12 + radius * math.sin(angle)))
    return (*points, points[0])


ICONS = {
    "Overview": tuple(
        ((x, y), (x + 7, y), (x + 7, y + 7), (x, y + 7), (x, y))
        for x, y in ((4, 4), (13, 4), (4, 13), (13, 13))
    ),
    "Processes": tuple(((x, y), (end, y)) for y, stop in ((6, 20), (12, 17), (18, 20))
                       for x, end in ((4, 4), (8, stop))),
    "Gaming": (
        ((7, 6), (17, 6), (20, 8), (22, 16), (21, 19), (18, 19), (15, 16),
         (9, 16), (6, 19), (3, 19), (2, 16), (4, 8), (7, 6)),
        ((8, 8), (8, 14)), ((5, 11), (11, 11)), ((16, 10), (16, 10)), ((18, 13), (18, 13)),
    ),
    "Storage": (
        ((3, 13), (6, 5), (18, 5), (21, 13), (21, 19), (3, 19), (3, 13), (21, 13)),
        ((7, 16), (7, 16)), ((12, 16), (17, 16)),
    ),
    "Settings": (
        gear_outline(),
        tuple((12 + 3.2 * math.cos(i * math.tau / 16),
               12 + 3.2 * math.sin(i * math.tau / 16)) for i in range(17)),
    ),
}


def touches_stroke(x, y, start, end):
    sx, sy = start
    dx, dy = end[0] - sx, end[1] - sy
    length = dx * dx + dy * dy
    fraction = min(1, max(0, ((x - sx) * dx + (y - sy) * dy) / length)) if length else 0
    return (x - sx - fraction * dx) ** 2 + (y - sy - fraction * dy) ** 2 <= 1.15 ** 2


class NavigationIcon(ctk.CTkImage):
    """Provide CTk with a DPI-scaled Tk image without requiring Pillow."""

    def __init__(self, master, name, color):
        self._configure_callback_list = []
        self.master = master
        self.color = color
        self.segments = tuple(segment for path in ICONS[name] for segment in zip(path, path[1:]))
        self.images = {}

    def create_scaled_photo_image(self, widget_scaling, appearance_mode):
        size = max(1, round(18 * widget_scaling))
        if size not in self.images:
            image = tk.PhotoImage(master=self.master, width=size, height=size)
            for row in range(size):
                y = (row + 0.5) * 24 / size
                for column in range(size):
                    x = (column + 0.5) * 24 / size
                    if any(touches_stroke(x, y, start, end) for start, end in self.segments):
                        image.put(self.color, to=(column, row))
            self.images[size] = image
        return self.images[size]
