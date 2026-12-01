import tkinter as _tk
import weakref
from tkinter import colorchooser as _colorchooser, filedialog as _filedialog, ttk as _ttk

import customtkinter as _ctk

from core.i18n import Text, resolve
from ui.animation import Tween
from ui.theme import blend
from ui.windows_branding import set_window_icon


_widgets = weakref.WeakSet()
_UNSET = object()


def refresh_language():
    for widget in tuple(_widgets):
        if widget.winfo_exists():
            widget.refresh_translation()


class Toolkit:
    def __init__(self, module, **overrides):
        self.module = module
        vars(self).update(overrides)

    def __getattr__(self, name):
        return getattr(self.module, name)


class Caption:
    translation_options = ("text", "placeholder_text")

    def __init__(self, *args, **kwargs):
        self._captions = {}
        self._translate_options(kwargs)
        super().__init__(*args, **kwargs)
        _widgets.add(self)

    def _translate_options(self, options):
        for key in self.translation_options:
            if key in options:
                self._captions[key] = options[key]
                options[key] = resolve(options[key])

    def configure(self, *args, **kwargs):
        self._translate_options(kwargs)
        return super().configure(*args, **kwargs)

    config = configure

    def refresh_translation(self):
        if self._captions:
            super().configure(**{key: resolve(value) for key, value in self._captions.items()})


class Label(Caption, _ctk.CTkLabel):
    pass


class Button(Caption, _ctk.CTkButton):
    def __init__(self, *args, **kwargs):
        self._hover_motion = Tween(self)
        super().__init__(*args, **kwargs)

    def configure(self, *args, **kwargs):
        if {"fg_color", "bg_color", "hover_color", "hover", "state"} & kwargs.keys():
            self._hover_motion.cancel()
        return super().configure(*args, **kwargs)

    config = configure

    def _on_enter(self, event=None):
        self._animate_hover(super()._on_enter, event)

    def _on_leave(self, event=None):
        self._animate_hover(super()._on_leave, event)

    def _animate_hover(self, change, event):
        # Keep CTk's pressed, disabled and pointer state handling.
        start = self._canvas.itemcget("inner_parts", "fill")
        change(event)
        finish = self._canvas.itemcget("inner_parts", "fill")
        if not start or not finish or start == finish:
            return
        start = "#" + "".join(f"{channel // 257:02x}" for channel in self.winfo_rgb(start))
        finish = "#" + "".join(f"{channel // 257:02x}" for channel in self.winfo_rgb(finish))

        def render(amount):
            color = blend(start, finish, amount)
            self._canvas.itemconfig("inner_parts", fill=color, outline=color)
            for label in (self._text_label, self._image_label):
                if label is not None:
                    label.configure(bg=color)

        self._hover_motion.start(render, duration=135)

    def destroy(self):
        self._hover_motion.cancel()
        super().destroy()


class CheckBox(Caption, _ctk.CTkCheckBox):
    pass


class Switch(Caption, _ctk.CTkSwitch):
    pass


class Entry(Caption, _ctk.CTkEntry):
    def refresh_translation(self):
        if "placeholder_text" not in self._captions:
            return
        # CTk's placeholder may be stored in its internal Entry during a refresh.
        if self._placeholder_text_active:
            self._deactivate_placeholder()
        super().refresh_translation()
        if not self._is_focused:
            self._activate_placeholder()


class TkLabel(Caption, _tk.Label):
    pass


class TkButton(Caption, _tk.Button):
    pass


class WindowTitle:
    def title(self, text=_UNSET):
        if text is _UNSET:
            return super().title()
        self._source_title = text
        _widgets.add(self)
        return super().title(resolve(text))

    def refresh_translation(self):
        super().title(resolve(self._source_title))
        callback = getattr(self, "language_changed", None)
        if callback is not None:
            callback()


class CTk(WindowTitle, _ctk.CTk):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        set_window_icon(self, default=True)


class Toplevel(WindowTitle, _ctk.CTkToplevel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        set_window_icon(self)


class TkToplevel(WindowTitle, _tk.Toplevel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        set_window_icon(self)


class OptionMenu(_ctk.CTkOptionMenu):
    def __init__(self, *args, values=None, **kwargs):
        self._source_values = list(values) if values is not None else [""]
        self._source_value = self._source_values[0] if self._source_values else ""
        super().__init__(*args, values=[resolve(value) for value in self._source_values], **kwargs)
        _widgets.add(self)

    def configure(self, *args, **kwargs):
        if "values" in kwargs:
            self._source_values = list(kwargs["values"])
            kwargs["values"] = [resolve(value) for value in self._source_values]
        return super().configure(*args, **kwargs)

    def cget(self, key):
        return list(self._source_values) if key == "values" else super().cget(key)

    def get(self):
        return self._source_value

    def set(self, value):
        self._source_value = value
        super().set(resolve(value))

    def _dropdown_callback(self, value):
        code = next((raw for raw in self._source_values if resolve(raw) == value), value)
        self.set(code)
        if self._command is not None:
            self._command(code)

    def refresh_translation(self):
        super().configure(values=[resolve(value) for value in self._source_values])
        self.set(self._source_value)


class SegmentedButton(_ctk.CTkSegmentedButton):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.refresh_translation()
        _widgets.add(self)

    def refresh_translation(self):
        for key, button in self._buttons_dict.items():
            button.configure(text=resolve(key))


class Canvas(_tk.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._texts = {}
        _widgets.add(self)

    def create_text(self, *args, **kwargs):
        source = kwargs.get("text", "")
        kwargs["text"] = resolve(source)
        item = super().create_text(*args, **kwargs)
        self._texts[item] = source
        return item

    def itemconfigure(self, tag, cnf=None, **kwargs):
        if "text" in kwargs:
            for item in self.find_withtag(tag):
                self._texts[item] = kwargs["text"]
            kwargs["text"] = resolve(kwargs["text"])
        return super().itemconfigure(tag, cnf, **kwargs)

    itemconfig = itemconfigure

    def delete(self, *tags):
        for tag in tags:
            for item in self.find_withtag(tag):
                self._texts.pop(item, None)
        return super().delete(*tags)

    def refresh_translation(self):
        for item, text in self._texts.items():
            super().itemconfigure(item, text=resolve(text))


class Treeview(_ttk.Treeview):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._headings = {}
        self._cells = {}
        _widgets.add(self)

    def heading(self, column, option=None, **kwargs):
        if "text" in kwargs:
            self._headings[column] = kwargs["text"]
            kwargs["text"] = resolve(kwargs["text"])
        return super().heading(column, option, **kwargs)

    def insert(self, parent, index, iid=None, **kwargs):
        values = kwargs.get("values", ())
        if any(isinstance(value, Text) for value in values):
            kwargs["values"] = [resolve(value) if isinstance(value, Text) else value for value in values]
            item = super().insert(parent, index, iid, **kwargs)
            self._cells[item] = dict(zip(self["columns"], values))
            return item
        return super().insert(parent, index, iid, **kwargs)

    def set(self, item, column=None, value=None):
        if isinstance(value, Text):
            self._cells.setdefault(item, {})[column] = value
            value = resolve(value)
        elif value is not None and item in self._cells:
            self._cells[item].pop(column, None)
        return super().set(item, column, value)

    def delete(self, *items):
        for item in items:
            self._cells.pop(item, None)
        return super().delete(*items)

    def refresh_translation(self):
        for column, source in self._headings.items():
            super().heading(column, text=resolve(source))
        for item, values in self._cells.items():
            if self.exists(item):
                for column, source in values.items():
                    if isinstance(source, Text):
                        super().set(item, column, resolve(source))


def native_dialog(function, **kwargs):
    if "title" in kwargs:
        kwargs["title"] = resolve(kwargs["title"])
    if "filetypes" in kwargs:
        kwargs["filetypes"] = [(resolve(caption), pattern) for caption, pattern in kwargs["filetypes"]]
    return function(**kwargs)


class Dialogs:
    def show(self, title, message, parent=None, *, question=False, icon=None, **_):
        if parent is None:
            parent = _tk._default_root
        if parent is None:
            return False
        parent = parent.winfo_toplevel()
        palette = getattr(parent, "p", None) or getattr(parent, "palette", None)
        if not palette:
            from ui.theme import LUNAR
            palette = LUNAR
        popup = Toplevel(parent, fg_color=palette["BG"])
        popup.withdraw()
        popup.title(title)
        popup.transient(parent)
        popup.resizable(False, False)
        result = False

        def finish(confirmed=False):
            nonlocal result
            result = confirmed
            popup.destroy()

        popup.protocol("WM_DELETE_WINDOW", finish)
        popup.bind("<Escape>", lambda _: finish())
        popup.bind("<Return>", lambda _: finish())
        accent = {"warning": "#FBBF24", "error": "#F87171"}.get(icon, palette["PURPLE"])
        Label(popup, text=title, text_color=accent, font=("Segoe UI", 17, "bold"),
              justify="left", wraplength=460).pack(anchor="w", padx=20, pady=(16, 5))
        Label(popup, text=message, text_color=palette["TEXT"], justify="left", wraplength=460).pack(
            anchor="w", padx=20, pady=(0, 12)
        )
        buttons = _ctk.CTkFrame(popup, fg_color="transparent")
        buttons.pack(fill="x", padx=20, pady=(0, 16))
        if question:
            Button(buttons, text="Yes", command=lambda: finish(True), width=85,
                   fg_color=palette["ACTIVE"], hover_color=palette["HOVER"]).pack(side="right", padx=(8, 0))
        safe = Button(buttons, text="No" if question else "OK", command=finish, width=85,
                      fg_color=palette["BUTTON"], hover_color=palette["HOVER"])
        safe.pack(side="right")
        previous_grab = parent.grab_current()
        popup.deiconify()
        popup.wait_visibility()
        popup.grab_set()
        popup.focus_set()
        popup.wait_window()
        if previous_grab and previous_grab.winfo_exists():
            previous_grab.grab_set()
        return result

    def askyesno(self, title, message, **kwargs):
        return self.show(title, message, question=True, **kwargs)

    showinfo = show

    def showwarning(self, title, message, **kwargs):
        return self.show(title, message, icon="warning", **kwargs)

    def showerror(self, title, message, **kwargs):
        return self.show(title, message, icon="error", **kwargs)


ctk = Toolkit(_ctk, CTk=CTk, CTkToplevel=Toplevel, CTkLabel=Label, CTkButton=Button, CTkCheckBox=CheckBox,
              CTkSwitch=Switch, CTkEntry=Entry, CTkOptionMenu=OptionMenu, CTkSegmentedButton=SegmentedButton)
tk = Toolkit(_tk, Canvas=Canvas, Label=TkLabel, Button=TkButton, Toplevel=TkToplevel)
ttk = Toolkit(_ttk, Treeview=Treeview)
messagebox = Dialogs()
filedialog = Toolkit(_filedialog, askdirectory=lambda **kwargs: native_dialog(_filedialog.askdirectory, **kwargs),
                     asksaveasfilename=lambda **kwargs: native_dialog(_filedialog.asksaveasfilename, **kwargs))
colorchooser = Toolkit(_colorchooser, askcolor=lambda **kwargs: native_dialog(_colorchooser.askcolor, **kwargs))
