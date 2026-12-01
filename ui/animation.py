import ctypes
import os
from ctypes import wintypes
from time import monotonic


def animations_enabled():
    if os.name != "nt":
        return True
    enabled = wintypes.BOOL()
    try:
        # SPI_GETCLIENTAREAANIMATION follows the Windows accessibility setting.
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return bool(enabled.value)
    except (AttributeError, OSError):
        pass
    return True


class Tween:
    def __init__(self, widget):
        self.widget = widget
        self.job = None

    def cancel(self):
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None

    def start(self, render, duration=150, *, on_complete=None):
        self.cancel()
        if not animations_enabled():
            render(1.0)
            if on_complete is not None:
                on_complete()
            return
        started = monotonic()

        def step():
            self.job = None
            progress = min(1.0, (monotonic() - started) * 1000 / duration)
            render(1 - (1 - progress) ** 3)
            if progress < 1:
                self.job = self.widget.after(16, step)
            elif on_complete is not None:
                on_complete()

        step()
