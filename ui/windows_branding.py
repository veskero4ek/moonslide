import base64
import ctypes
import os
import tkinter as tk
from ctypes import wintypes as w
from functools import lru_cache

from core.paths import APP_ICON


# Keep in sync with TaskbarAppId in MoonSlide.iss.
APP_ID = "MoonSlide.Monitor.Desktop"
TRAY_CALLBACK = 0x8000 + 1
TRAY_ID = 1
GA_ROOT = 2
WM_LBUTTONUP = 0x0202
WM_NCDESTROY = 0x0082
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1


def set_taskbar_identity():
    if os.name == "nt":
        try:
            set_app_id = winapi(ctypes.windll.shell32, "SetCurrentProcessExplicitAppUserModelID",
                                ctypes.c_long, w.LPCWSTR)
            set_app_id(APP_ID)
        except (AttributeError, OSError):
            pass


def set_window_icon(window, *, default=False):
    if os.name != "nt" or not APP_ICON.is_file():
        return
    try:
        window.iconbitmap(str(APP_ICON))
        if default:
            window.iconbitmap(default=str(APP_ICON))
    except tk.TclError:
        pass
    if default:
        window.bind("<Map>", lambda event: set_taskbar_window_icon(window) if event.widget is window else None,
                    add="+")


@lru_cache(maxsize=2)
def taskbar_icon(width, height):
    # The HWND uses these handles until the process exits.
    return load_app_icon(width, height)


def set_taskbar_window_icon(window):
    user = ctypes.windll.user32
    ancestor = winapi(user, "GetAncestor", w.HWND, w.HWND, w.UINT)
    hwnd = ancestor(window.winfo_id(), GA_ROOT)
    if not hwnd:
        return
    send = winapi(user, "SendMessageW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    for kind, width_metric, height_metric in ((ICON_BIG, 11, 12), (ICON_SMALL, 49, 50)):
        handle = taskbar_icon(user.GetSystemMetrics(width_metric), user.GetSystemMetrics(height_metric))
        if handle:
            send(hwnd, WM_SETICON, kind, handle)


def load_app_icon(width, height):
    load_image = winapi(ctypes.windll.user32, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR,
                        w.UINT, ctypes.c_int, ctypes.c_int, w.UINT)
    return load_image(None, str(APP_ICON), 1, width, height, 0x0010)


class IconInfo(ctypes.Structure):
    _fields_ = [("is_icon", w.BOOL), ("x", w.DWORD), ("y", w.DWORD),
                ("mask", w.HBITMAP), ("color", w.HBITMAP)]


def brand_icon(master, size=28):
    from core.game_artwork import bitmap_png

    if os.name != "nt" or not APP_ICON.is_file():
        return None
    try:
        from PIL import Image, ImageOps, ImageTk

        with Image.open(APP_ICON) as source:
            image = source.convert("RGBA")
            bounds = image.getchannel("A").getbbox()
            if bounds:
                image = image.crop(bounds)
            image = ImageOps.contain(image, (size, size), Image.Resampling.LANCZOS)
            return ImageTk.PhotoImage(image, master=master)
    except (ImportError, OSError, ValueError, tk.TclError):
        pass

    user = ctypes.windll.user32
    get_info = winapi(user, "GetIconInfo", w.BOOL, w.HICON, ctypes.POINTER(IconInfo))
    destroy = winapi(user, "DestroyIcon", w.BOOL, w.HICON)
    delete = winapi(ctypes.windll.gdi32, "DeleteObject", w.BOOL, w.HANDLE)
    icon = load_app_icon(size, size)
    if not icon:
        return None
    info = IconInfo()
    try:
        if get_info(icon, ctypes.byref(info)) and info.color:
            data = bitmap_png(info.color)
            if data:
                return tk.PhotoImage(master=master, data=base64.b64encode(data).decode("ascii"), format="png")
    except tk.TclError:
        return None
    finally:
        if info.color:
            delete(info.color)
        if info.mask:
            delete(info.mask)
        destroy(icon)
    return None


class NotifyIconData(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT),
        ("uFlags", w.UINT), ("uCallbackMessage", w.UINT), ("hIcon", w.HICON),
        ("szTip", w.WCHAR * 128), ("dwState", w.DWORD), ("dwStateMask", w.DWORD),
        ("szInfo", w.WCHAR * 256), ("uTimeoutOrVersion", w.UINT),
        ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
        ("guidItem", ctypes.c_ubyte * 16), ("hBalloonIcon", w.HICON),
    ]


def winapi(library, name, return_type, *parameters):
    function = getattr(library, name)
    function.restype = return_type
    function.argtypes = parameters
    return function


class WindowsTray:
    def __init__(self, window):
        self.window = window
        self.data = None
        self.icon = None
        self.subclassed = False

    def install(self):
        if os.name != "nt" or not APP_ICON.is_file():
            return
        user = ctypes.windll.user32
        controls = ctypes.windll.comctl32
        pointer = ctypes.c_size_t
        lresult = ctypes.c_ssize_t
        callback_type = ctypes.WINFUNCTYPE(lresult, w.HWND, w.UINT, w.WPARAM, w.LPARAM, pointer, pointer)
        ancestor = winapi(user, "GetAncestor", w.HWND, w.HWND, w.UINT)
        register_message = winapi(user, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
        set_subclass = winapi(controls, "SetWindowSubclass", w.BOOL, w.HWND, callback_type, pointer, pointer)
        self.remove_subclass = winapi(controls, "RemoveWindowSubclass", w.BOOL, w.HWND, callback_type, pointer)
        self.next_message = winapi(controls, "DefSubclassProc", lresult, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        self.notify = winapi(ctypes.windll.shell32, "Shell_NotifyIconW", w.BOOL,
                             w.DWORD, ctypes.POINTER(NotifyIconData))
        self.destroy_icon = winapi(user, "DestroyIcon", w.BOOL, w.HICON)
        self.taskbar_created = register_message("TaskbarCreated")
        self.hwnd = ancestor(self.window.winfo_id(), GA_ROOT)
        if not self.hwnd:
            return
        self.icon = load_app_icon(user.GetSystemMetrics(49), user.GetSystemMetrics(50))
        if not self.icon:
            return
        self.callback = callback_type(self.process_message)
        self.subclassed = bool(set_subclass(self.hwnd, self.callback, TRAY_ID, 0))
        if not self.subclassed:
            self.close()
            return
        self.data = NotifyIconData()
        self.data.cbSize = ctypes.sizeof(self.data)
        self.data.hWnd = self.hwnd
        self.data.uID = TRAY_ID
        self.data.uFlags = 0x1 | 0x2 | 0x4  # Callback, icon, tooltip.
        self.data.uCallbackMessage = TRAY_CALLBACK
        self.data.hIcon = self.icon
        self.data.szTip = "MoonSlide Monitor"
        self.notify(0, ctypes.byref(self.data))  # NIM_ADD

    def process_message(self, hwnd, message, wparam, lparam, subclass_id, reference):
        if message == TRAY_CALLBACK and wparam == TRAY_ID:
            if lparam == WM_LBUTTONUP:
                try:
                    self.window.after_idle(self.restore_window)
                except tk.TclError:
                    pass
            return 0
        if self.taskbar_created and message == self.taskbar_created and self.data is not None:
            self.notify(0, ctypes.byref(self.data))
        elif message == WM_NCDESTROY:
            self.close()
        return self.next_message(hwnd, message, wparam, lparam)

    def restore_window(self):
        if not self.window.closing:
            self.window.deiconify()
            self.window.lift()
            self.window.focus_force()

    def close(self):
        if self.data is not None:
            self.notify(2, ctypes.byref(self.data))  # NIM_DELETE
            self.data = None
        if self.subclassed:
            self.remove_subclass(self.hwnd, self.callback, TRAY_ID)
            self.subclassed = False
        if self.icon:
            self.destroy_icon(self.icon)
            self.icon = None
